// Linked only by `firec tune`. The executable owns the plan and any compiled
// Metal archive. No user-supplied cache path or executable sidecar is read.
#import "metal.h"
#include <mach-o/getsect.h>
#include <mach-o/ldsyms.h>
#include <sys/sysctl.h>
#include <unistd.h>

static const uint8_t *plan;
static unsigned long remaining;
static bool recording;
static id<MTLBinaryArchive> archive;

static void loadPlan(void) {
    unsigned long size;
    const uint8_t *bytes = getsectiondata(&_mh_execute_header, "__TEXT", "__fire_plan", &size);
    if (!bytes || !size) return;
    if (size == 1 && bytes[0] == '!') {
        // Only the private probe built in the tuner's temporary directory.
        recording = true;
        return;
    }
    const char *keys[] = {"hw.model", "machdep.cpu.brand_string", "kern.osversion"};
    for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++) {
        char value[256];
        size_t length = sizeof(value);
        if (sysctlbyname(keys[i], value, &length, NULL, 0) || !length || length > size ||
            memcmp(bytes, value, length)) {
            if (getenv("FIRE_TRACE")) fprintf(stderr, "Fire plan: different hardware or OS; using auto\n");
            return;
        }
        bytes += length;
        size -= length;
    }
    plan = bytes;
    remaining = size;
    if (getenv("FIRE_TRACE")) fprintf(stderr, "Fire plan: matched %lu maps\n", size);
}

const char *fire_preferred(void) {
    static bool loaded;
    if (!loaded) { loadPlan(); loaded = true; }
    if (!remaining) return NULL;
    remaining--;
    switch (*plan++) {
        case 's': return "scalar";
        case 'n': return "neon";
        case 'm': return "metal";
        default: return NULL;
    }
}

static void saveArchive(void) {
    @autoreleasepool {
        NSURL *url = [NSURL fileURLWithPath:@"pipelines.metallib"];
        if (archive && ![archive serializeToURL:url error:nil])
            fprintf(stderr, "Fire tune: unable to persist Metal pipelines\n");
    }
}

// Metal's archive API requires a URL. Materialize the signed section in a
// private temporary file for the duration of the open, then unlink it.
static id<MTLBinaryArchive> openArchive(id<MTLDevice> gpu) {
    unsigned long size;
    const uint8_t *data = getsectiondata(&_mh_execute_header, "__TEXT", "__fire_archive", &size);
    if (!data || !size) return nil;
    char path[PATH_MAX];
    size_t n = confstr(_CS_DARWIN_USER_TEMP_DIR, path, sizeof(path));
    if (!n || n >= sizeof(path) || strlcat(path, "/fire.XXXXXX", sizeof(path)) >= sizeof(path)) return nil;
    int fd = mkstemp(path);
    if (fd < 0) return nil;
    id<MTLBinaryArchive> opened = nil;
    if (write(fd, data, size) == (ssize_t)size) {
        MTLBinaryArchiveDescriptor *desc = [MTLBinaryArchiveDescriptor new];
        desc.url = [NSURL fileURLWithFileSystemRepresentation:path isDirectory:NO relativeToURL:nil];
        opened = [gpu newBinaryArchiveWithDescriptor:desc error:nil];
    }
    unlink(path);
    close(fd);
    return opened;
}

id<MTLComputePipelineState> fire_archived(id<MTLFunction> fn) {
    static bool attempted;
    if (!attempted) {
        attempted = true;
        if (recording) {
            archive = [fn.device newBinaryArchiveWithDescriptor:[MTLBinaryArchiveDescriptor new] error:nil];
            if (archive) atexit(saveArchive);
        } else if (plan) archive = openArchive(fn.device);
    }
    if (!archive) return nil;
    MTLComputePipelineDescriptor *desc = [MTLComputePipelineDescriptor new];
    desc.computeFunction = fn;
    if (recording) {
        [archive addComputePipelineFunctionsWithDescriptor:desc error:nil];
        return nil;
    }
    desc.binaryArchives = @[archive];
    id<MTLComputePipelineState> state = [fn.device newComputePipelineStateWithDescriptor:desc
        options:MTLPipelineOptionFailOnBinaryArchiveMiss reflection:nil error:nil];
    if (getenv("FIRE_TRACE")) fprintf(stderr, "Metal archive: %s\n", state ? "hit" : "miss");
    return state;
}
