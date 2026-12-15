// Synchronous, single-threaded Metal resources shared by checked Fire maps.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

id<MTLComputePipelineState> fire_pipeline(const char *source, NSString *entry);
id<MTLCommandQueue> fire_queue(void);
bool fire_reserve(id<MTLBuffer> __strong *buffer, size_t bytes);
