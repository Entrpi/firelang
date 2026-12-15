// One multiplexed Responses connection. Fire owns the transcripts and decides
// whether a request can be continued; the transport never replays a send.
#import <Foundation/Foundation.h>

@interface FireSocketDelegate : NSObject <NSURLSessionWebSocketDelegate>
@property(nonatomic, strong) dispatch_semaphore_t ready;
@property(atomic) BOOL opened;
@end

@implementation FireSocketDelegate
- (void)URLSession:(NSURLSession *)session webSocketTask:(NSURLSessionWebSocketTask *)task
        didOpenWithProtocol:(NSString *)protocol {
    self.opened = YES;
    dispatch_semaphore_signal(self.ready);
}
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
        didCompleteWithError:(NSError *)error {
    dispatch_semaphore_signal(self.ready);
}
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
        willPerformHTTPRedirection:(NSHTTPURLResponse *)response newRequest:(NSURLRequest *)request
        completionHandler:(void (^)(NSURLRequest *))done {
    done(nil);
}
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
        didReceiveChallenge:(NSURLAuthenticationChallenge *)challenge
        completionHandler:(void (^)(NSURLSessionAuthChallengeDisposition, NSURLCredential *))done {
    BOOL tls = [challenge.protectionSpace.authenticationMethod isEqual:NSURLAuthenticationMethodServerTrust];
    done(tls ? NSURLSessionAuthChallengePerformDefaultHandling : NSURLSessionAuthChallengeCancelAuthenticationChallenge, nil);
}
@end

static NSURLSession *session;
static NSURLSessionWebSocketTask *task;
static dispatch_time_t deadline;
static NSTimeInterval openedAt;

uint64_t fire_ws_reset(void) {
    if (!session) return 0;
    @autoreleasepool {
        [session invalidateAndCancel];
        task = nil;
        session = nil;
    }
    return 0;
}

// 1 fresh, 2 reused, 3 explicitly unsupported upgrade (no prompt sent).
uint64_t fire_ws_open(const char *endpoint, const char *key, const char *account, const char *sessionKey) {
    @autoreleasepool {
        NSURLComponents *url = [NSURLComponents componentsWithString:@(endpoint)];
        if (!url.host.length || url.user || url.password || url.fragment) return 0;
        if ([url.scheme isEqual:@"https"]) url.scheme = @"wss";
        else if ([url.scheme isEqual:@"http"]) {
            if ([url.host isEqual:@"localhost"]) url.host = @"127.0.0.1";
            if (![@[@"127.0.0.1", @"[::1]", @"::1"] containsObject:url.host]) return 0;
            url.scheme = @"ws";
        } else return 0;
        if (!url.URL) return 0;
        deadline = dispatch_time(DISPATCH_TIME_NOW, 120 * NSEC_PER_SEC);
        if (task && NSProcessInfo.processInfo.systemUptime - openedAt < 59 * 60 &&
            task.state == NSURLSessionTaskStateRunning &&
            task.closeCode == NSURLSessionWebSocketCloseCodeInvalid && [task.originalRequest.URL isEqual:url.URL]) return 2;
        fire_ws_reset();
        NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:url.URL];
        if (key && *key) {
            if (strpbrk(key, "\r\n")) return 0;
            [request setValue:[@"Bearer " stringByAppendingString:@(key)] forHTTPHeaderField:@"Authorization"];
        }
        if (account) {
            [request setValue:@(account) forHTTPHeaderField:@"ChatGPT-Account-Id"];
            [request setValue:@"fire_code" forHTTPHeaderField:@"originator"];
            [request setValue:@"responses_websockets=2026-02-06" forHTTPHeaderField:@"OpenAI-Beta"];
            if (sessionKey) [request setValue:@(sessionKey) forHTTPHeaderField:@"session-id"];
        }
        NSURLSessionConfiguration *config = NSURLSessionConfiguration.ephemeralSessionConfiguration;
        config.connectionProxyDictionary = @{};
        config.URLCache = nil;
        config.HTTPCookieStorage = nil;
        config.URLCredentialStorage = nil;
        config.HTTPShouldSetCookies = NO;
        config.timeoutIntervalForRequest = 120;
        FireSocketDelegate *delegate = [FireSocketDelegate new];
        delegate.ready = dispatch_semaphore_create(0);
        session = [NSURLSession sessionWithConfiguration:config delegate:delegate delegateQueue:nil];
        task = [session webSocketTaskWithRequest:request];
        task.maximumMessageSize = 1048576;
        [task resume];
        dispatch_time_t connectBy = dispatch_time(DISPATCH_TIME_NOW, 15 * NSEC_PER_SEC);
        if (!dispatch_semaphore_wait(delegate.ready, connectBy) && delegate.opened) {
            openedAt = NSProcessInfo.processInfo.systemUptime;
            return 1;
        }
        NSHTTPURLResponse *response = (NSHTTPURLResponse *)task.response;
        NSInteger status = [response isKindOfClass:NSHTTPURLResponse.class] ? response.statusCode : 0;
        fire_ws_reset();
        return (status == 404 || status == 405 || status == 426 || status == 501) ? 3 : 0;
    }
}

uint64_t fire_ws_send(const char *frame) {
    @autoreleasepool {
        if (!task || !frame || strlen(frame) > 524288) return 0;
        NSString *text = [NSString stringWithUTF8String:frame];
        if (!text) return 0;
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        __block BOOL sent = NO;
        [task sendMessage:[[NSURLSessionWebSocketMessage alloc] initWithString:text] completionHandler:^(NSError *error) {
            sent = error == nil;
            dispatch_semaphore_signal(done);
        }];
        return !dispatch_semaphore_wait(done, deadline) && sent;
    }
}

// Each returned UTF-8 buffer belongs to Fire, which bounds cumulative bytes
// separately for each lane. Binary, truncated and NUL-bearing data fail.
char *fire_ws_next(void) {
    @autoreleasepool {
        if (!task) return NULL;
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        __block NSString *text = nil;
        [task receiveMessageWithCompletionHandler:^(NSURLSessionWebSocketMessage *message, NSError *error) {
            if (!error && message.type == NSURLSessionWebSocketMessageTypeString) text = message.string;
            dispatch_semaphore_signal(done);
        }];
        if (dispatch_semaphore_wait(done, deadline)) return NULL;
        NSUInteger n = [text lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
        if (!n || n > (NSUInteger)task.maximumMessageSize) return NULL;
        const char *bytes = text.UTF8String;
        return bytes && strlen(bytes) == n ? strdup(bytes) : NULL;
    }
}
