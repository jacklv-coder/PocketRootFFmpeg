#import <AVFoundation/AVFoundation.h>
#import <UIKit/UIKit.h>
#import <sys/sysctl.h>
#import <fcntl.h>
#import <string.h>
#import <unistd.h>

@import PocketRootFFmpegBackend;

static NSString *const PRCheckJPEG = @"thumbnailJPEG";
static NSString *const PRCheckPNG = @"thumbnailPNG";
static NSString *const PRCheckCancellation = @"cancellation";
static NSString *const PRCheckTimeout = @"timeout";
static NSString *const PRCheckOutputLimit = @"outputLimit";

@interface PRIntegrationViewController : UIViewController
@property(nonatomic, strong) UIStackView *resultsStack;
@property(nonatomic, strong) UILabel *summaryLabel;
@property(nonatomic, strong) UITextView *evidenceView;
@property(nonatomic, strong) UIButton *runButton;
@property(nonatomic, strong) UIButton *evidenceCopyButton;
@property(nonatomic, strong) NSMutableDictionary<NSString *, NSNumber *> *checks;
@property(nonatomic, copy) NSString *deviceModel;
@property(nonatomic) BOOL hasStarted;
@property(nonatomic) BOOL cancellationInFlight;
@property(nonatomic) BOOL runCompletionRendered;
@end

@implementation PRIntegrationViewController

- (void)viewDidLoad {
    [super viewDidLoad];
    self.title = @"FFmpeg Release Test";
    self.view.backgroundColor = UIColor.systemBackgroundColor;
    self.checks = [@{
        PRCheckJPEG: @NO,
        PRCheckPNG: @NO,
        PRCheckCancellation: @NO,
        PRCheckTimeout: @NO,
        PRCheckOutputLimit: @NO,
    } mutableCopy];
    self.deviceModel = [self hardwareModel];

    self.summaryLabel = [[UILabel alloc] init];
    self.summaryLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleBody];
    self.summaryLabel.numberOfLines = 0;

    self.resultsStack = [[UIStackView alloc] init];
    self.resultsStack.axis = UILayoutConstraintAxisVertical;
    self.resultsStack.spacing = 10;

    self.evidenceView = [[UITextView alloc] init];
    self.evidenceView.editable = NO;
    self.evidenceView.font = [UIFont monospacedSystemFontOfSize:12 weight:UIFontWeightRegular];
    self.evidenceView.backgroundColor = UIColor.secondarySystemBackgroundColor;
    self.evidenceView.layer.cornerRadius = 12;

    self.runButton = [UIButton buttonWithType:UIButtonTypeSystem];
    [self.runButton setTitle:@"Run All Checks" forState:UIControlStateNormal];
    self.runButton.titleLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleHeadline];
    [self.runButton addTarget:self action:@selector(runAllChecks) forControlEvents:UIControlEventTouchUpInside];

    self.evidenceCopyButton = [UIButton buttonWithType:UIButtonTypeSystem];
    [self.evidenceCopyButton setTitle:@"Copy Evidence JSON" forState:UIControlStateNormal];
    [self.evidenceCopyButton addTarget:self action:@selector(copyEvidence) forControlEvents:UIControlEventTouchUpInside];
    self.evidenceCopyButton.enabled = NO;

    UIStackView *buttons = [[UIStackView alloc] initWithArrangedSubviews:@[
        self.runButton, self.evidenceCopyButton
    ]];
    buttons.axis = UILayoutConstraintAxisHorizontal;
    buttons.distribution = UIStackViewDistributionFillEqually;
    buttons.spacing = 12;

    UIStackView *content = [[UIStackView alloc] initWithArrangedSubviews:@[
        self.summaryLabel, self.resultsStack, buttons, self.evidenceView
    ]];
    content.axis = UILayoutConstraintAxisVertical;
    content.spacing = 16;
    content.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:content];
    [NSLayoutConstraint activateConstraints:@[
        [content.leadingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.leadingAnchor constant:20],
        [content.trailingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.trailingAnchor constant:-20],
        [content.topAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor constant:20],
        [content.bottomAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.bottomAnchor constant:-20],
        [self.evidenceView.heightAnchor constraintGreaterThanOrEqualToConstant:220],
    ]];
    [self renderResultsWithRunningCheck:nil detail:nil];
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    if (!self.hasStarted) {
        self.hasStarted = YES;
        [self runAllChecks];
    }
}

- (NSString *)hardwareModel {
    size_t size = 0;
    if (sysctlbyname("hw.machine", NULL, &size, NULL, 0) != 0 || size == 0) {
        return @"unknown";
    }
    char *value = calloc(size, 1);
    if (value == NULL || sysctlbyname("hw.machine", value, &size, NULL, 0) != 0) {
        free(value);
        return @"unknown";
    }
    NSString *result = [NSString stringWithUTF8String:value] ?: @"unknown";
    free(value);
    return result;
}

- (BOOL)isPhysicalIPhone {
    NSRegularExpression *expression = [NSRegularExpression
        regularExpressionWithPattern:@"^iPhone[0-9]+,[0-9]+$"
        options:0 error:nil];
    NSRange range = NSMakeRange(0, self.deviceModel.length);
    return [expression firstMatchInString:self.deviceModel options:0 range:range] != nil;
}

- (NSArray<NSString *> *)orderedChecks {
    return @[PRCheckJPEG, PRCheckPNG, PRCheckCancellation, PRCheckTimeout, PRCheckOutputLimit];
}

- (void)renderResultsWithRunningCheck:(NSString *)running detail:(NSString *)detail {
    for (UIView *view in self.resultsStack.arrangedSubviews.copy) {
        [self.resultsStack removeArrangedSubview:view];
        [view removeFromSuperview];
    }
    for (NSString *name in self.orderedChecks) {
        UILabel *label = [[UILabel alloc] init];
        BOOL passed = [self.checks[name] boolValue];
        NSString *state = passed ? @"✓" : ([running isEqualToString:name] ? @"…" : @"○");
        label.text = [NSString stringWithFormat:@"%@  %@", state, name];
        label.font = [UIFont monospacedSystemFontOfSize:16 weight:UIFontWeightMedium];
        label.textColor = passed ? UIColor.systemGreenColor : UIColor.labelColor;
        [self.resultsStack addArrangedSubview:label];
    }
    NSString *eligibility = self.isPhysicalIPhone
        ? @"Physical iPhone evidence is eligible."
        : @"Functional precheck only; this is not a physical iPhone.";
    self.summaryLabel.text = [NSString stringWithFormat:@"Device: %@\n%@%@",
        self.deviceModel, eligibility, detail.length > 0 ? [@"\n" stringByAppendingString:detail] : @""];
}

- (void)runAllChecks {
    self.runButton.enabled = NO;
    self.runCompletionRendered = NO;
    self.evidenceCopyButton.enabled = NO;
    for (NSString *name in self.orderedChecks) {
        self.checks[name] = @NO;
    }
    [self renderResultsWithRunningCheck:@"fixture" detail:@"Creating local H.264 fixture…"];

    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSError *error = nil;
        NSURL *fixture = [self createFixture:&error];
        if (fixture == nil) {
            [self finishWithDetail:[NSString stringWithFormat:@"Fixture failed: %@", error.localizedDescription]];
            return;
        }
        NSString *detail = @"All backend checks passed.";
        NSArray<NSString *> *checks = self.orderedChecks;
        for (NSString *name in checks) {
            dispatch_sync(dispatch_get_main_queue(), ^{
                [self renderResultsWithRunningCheck:name detail:nil];
            });
            NSString *failure = nil;
            BOOL passed = [self runCheck:name fixture:fixture failure:&failure];
            self.checks[name] = @(passed);
            if (!passed) {
                detail = [NSString stringWithFormat:@"%@ failed: %@", name, failure ?: @"unknown"];
                break;
            }
        }
        [[NSFileManager defaultManager] removeItemAtURL:fixture error:nil];
        [self finishWithDetail:detail];
    });
}

- (void)finishWithDetail:(NSString *)detail {
    dispatch_async(dispatch_get_main_queue(), ^{
        [self renderResultsWithRunningCheck:nil detail:detail];
        self.evidenceView.text = [self evidenceJSON];
        NSLog(@"[PocketRootFFmpegIntegration] evidence=%@", self.evidenceView.text);
        self.evidenceCopyButton.enabled = YES;
        self.runCompletionRendered = YES;
        self.runButton.enabled = !self.cancellationInFlight;
    });
}

- (void)cancelWriterAsync:(AVAssetWriter *)writer outputURL:(NSURL *)url {
    dispatch_sync(dispatch_get_main_queue(), ^{
        self.cancellationInFlight = YES;
        self.runButton.enabled = NO;
    });
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        [writer cancelWriting];
        [[NSFileManager defaultManager] removeItemAtURL:url error:nil];
        dispatch_async(dispatch_get_main_queue(), ^{
            self.cancellationInFlight = NO;
            self.runButton.enabled = self.runCompletionRendered;
        });
    });
}

- (NSURL *)createFixture:(NSError **)error {
    NSString *name = [NSString stringWithFormat:@"fixture-%@.mp4", NSUUID.UUID.UUIDString];
    NSURL *url = [NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:name]];
    AVAssetWriter *writer = [[AVAssetWriter alloc] initWithURL:url fileType:AVFileTypeMPEG4 error:error];
    if (writer == nil) {
        return nil;
    }
    const NSInteger width = 1280;
    const NSInteger height = 720;
    NSDictionary *settings = @{
        AVVideoCodecKey: AVVideoCodecTypeH264,
        AVVideoWidthKey: @(width),
        AVVideoHeightKey: @(height),
    };
    AVAssetWriterInput *input = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeVideo
                                                                    outputSettings:settings];
    NSDictionary *attributes = @{
        (NSString *)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA),
        (NSString *)kCVPixelBufferWidthKey: @(width),
        (NSString *)kCVPixelBufferHeightKey: @(height),
    };
    AVAssetWriterInputPixelBufferAdaptor *adaptor =
        [AVAssetWriterInputPixelBufferAdaptor assetWriterInputPixelBufferAdaptorWithAssetWriterInput:input
                                                                          sourcePixelBufferAttributes:attributes];
    if (![writer canAddInput:input]) {
        if (error != NULL) {
            *error = [NSError errorWithDomain:@"PocketRootFFmpegIntegration" code:1
                                     userInfo:@{NSLocalizedDescriptionKey: @"AVAssetWriter rejected its video input."}];
        }
        [[NSFileManager defaultManager] removeItemAtURL:url error:nil];
        return nil;
    }
    [writer addInput:input];
    if (![writer startWriting]) {
        if (error != NULL) {
            *error = writer.error;
        }
        [[NSFileManager defaultManager] removeItemAtURL:url error:nil];
        return nil;
    }
    [writer startSessionAtSourceTime:kCMTimeZero];
    NSDate *frameDeadline = [NSDate dateWithTimeIntervalSinceNow:15];
    for (NSInteger frame = 0; frame < 60; frame++) {
        while (!input.readyForMoreMediaData) {
            if (writer.status == AVAssetWriterStatusFailed ||
                writer.status == AVAssetWriterStatusCancelled ||
                frameDeadline.timeIntervalSinceNow <= 0) {
                if (error != NULL) {
                    *error = writer.error ?: [NSError
                        errorWithDomain:@"PocketRootFFmpegIntegration" code:2
                        userInfo:@{NSLocalizedDescriptionKey: @"Timed out while creating the fixture."}];
                }
                [self cancelWriterAsync:writer outputURL:url];
                return nil;
            }
            [NSThread sleepForTimeInterval:0.002];
        }
        CVPixelBufferRef pixelBuffer = NULL;
        CVReturn result = CVPixelBufferPoolCreatePixelBuffer(NULL, adaptor.pixelBufferPool, &pixelBuffer);
        if (result != kCVReturnSuccess || pixelBuffer == NULL) {
            [writer cancelWriting];
            if (error != NULL) {
                *error = [NSError errorWithDomain:@"PocketRootFFmpegIntegration" code:2
                                         userInfo:@{NSLocalizedDescriptionKey: @"Could not allocate a fixture frame."}];
            }
            [[NSFileManager defaultManager] removeItemAtURL:url error:nil];
            return nil;
        }
        CVPixelBufferLockBaseAddress(pixelBuffer, 0);
        uint8_t *bytes = CVPixelBufferGetBaseAddress(pixelBuffer);
        size_t byteCount = CVPixelBufferGetBytesPerRow(pixelBuffer) * CVPixelBufferGetHeight(pixelBuffer);
        memset(bytes, (int)((frame * 7) % 255), byteCount);
        CVPixelBufferUnlockBaseAddress(pixelBuffer, 0);
        BOOL appended = [adaptor appendPixelBuffer:pixelBuffer withPresentationTime:CMTimeMake(frame, 30)];
        CVPixelBufferRelease(pixelBuffer);
        if (!appended) {
            [writer cancelWriting];
            if (error != NULL) {
                *error = writer.error;
            }
            [[NSFileManager defaultManager] removeItemAtURL:url error:nil];
            return nil;
        }
    }
    [input markAsFinished];
    dispatch_semaphore_t semaphore = dispatch_semaphore_create(0);
    [writer finishWritingWithCompletionHandler:^{ dispatch_semaphore_signal(semaphore); }];
    long waitResult = dispatch_semaphore_wait(
        semaphore,
        dispatch_time(DISPATCH_TIME_NOW, (int64_t)(15 * NSEC_PER_SEC))
    );
    if (waitResult != 0) {
        if (error != NULL) {
            *error = [NSError errorWithDomain:@"PocketRootFFmpegIntegration" code:3
                                     userInfo:@{NSLocalizedDescriptionKey: @"Timed out while finalizing the fixture."}];
        }
        [self cancelWriterAsync:writer outputURL:url];
        return nil;
    }
    if (writer.status != AVAssetWriterStatusCompleted) {
        if (error != NULL) {
            *error = writer.error;
        }
        [[NSFileManager defaultManager] removeItemAtURL:url error:nil];
        return nil;
    }
    return url;
}

- (BOOL)runCheck:(NSString *)name fixture:(NSURL *)fixture failure:(NSString **)failure {
    PRFFmpegThumbnailFormat format = [name isEqualToString:PRCheckPNG]
        ? PRFFmpegThumbnailFormatPNG : PRFFmpegThumbnailFormatJPEG;
    int64_t timeout = [name isEqualToString:PRCheckTimeout] ? 1 : 10000;
    uint64_t limit = [name isEqualToString:PRCheckOutputLimit] ? 1 : 8 * 1024 * 1024;
    PRFFmpegCancellation *cancellation = prffmpeg_cancellation_create();
    if (cancellation == NULL) {
        if (failure != NULL) *failure = @"Cancellation allocation failed.";
        return NO;
    }
    if ([name isEqualToString:PRCheckCancellation]) {
        prffmpeg_cancellation_cancel(cancellation);
    }
    NSString *outputPath = [NSTemporaryDirectory() stringByAppendingPathComponent:
        [NSString stringWithFormat:@"thumbnail-%@-%@", name, NSUUID.UUID.UUIDString]];
    int inputFD = open(fixture.fileSystemRepresentation, O_RDONLY);
    int outputFD = open(outputPath.fileSystemRepresentation, O_CREAT | O_EXCL | O_RDWR, 0600);
    char diagnostic[256] = {0};
    PRFFmpegStatus status = prffmpeg_extract_thumbnail(
        inputFD, outputFD, 1.0, format, timeout, limit, cancellation,
        diagnostic, sizeof(diagnostic)
    );
    if (inputFD >= 0) close(inputFD);
    if (outputFD >= 0) close(outputFD);
    prffmpeg_cancellation_destroy(cancellation);

    PRFFmpegStatus expected = PRFFmpegStatusOK;
    if ([name isEqualToString:PRCheckCancellation]) expected = PRFFmpegStatusCancelled;
    if ([name isEqualToString:PRCheckTimeout]) expected = PRFFmpegStatusTimedOut;
    if ([name isEqualToString:PRCheckOutputLimit]) expected = PRFFmpegStatusOutputLimitExceeded;
    BOOL passed = status == expected;
    if (passed && expected == PRFFmpegStatusOK) {
        passed = [UIImage imageWithContentsOfFile:outputPath] != nil;
    }
    if (!passed && failure != NULL) {
        *failure = [NSString stringWithFormat:@"expected=%d actual=%d diagnostic=%s",
            expected, status, diagnostic];
    }
    [[NSFileManager defaultManager] removeItemAtPath:outputPath error:nil];
    return passed;
}

- (NSString *)evidenceJSON {
    BOOL allPassed = YES;
    for (NSNumber *value in self.checks.allValues) {
        allPassed = allPassed && value.boolValue;
    }
    NSString *status = self.isPhysicalIPhone ? @"passed" : @"pending";
    if (!allPassed) status = @"pending";
    NSISO8601DateFormatter *formatter = [[NSISO8601DateFormatter alloc] init];
    NSDictionary *info = NSBundle.mainBundle.infoDictionary;
    NSDictionary *document = @{
        @"schemaVersion": @1,
        @"releaseTag": @"v0.1.0",
        @"status": status,
        @"testedCommit": info[@"PRTestedCommit"] ?: @"unknown",
        @"testedAt": [formatter stringFromDate:NSDate.date],
        @"deviceModel": self.deviceModel,
        @"osVersion": UIDevice.currentDevice.systemVersion,
        @"xcodeVersion": info[@"PRXcodeVersion"] ?: @"unknown",
        @"deliveryManifestSHA256": info[@"PRDeliveryManifestSHA256"] ?: @"unknown",
        @"checks": self.checks,
        @"notes": self.isPhysicalIPhone
            ? @"Generated by the reviewed physical-iPhone integration host."
            : @"Simulator functional precheck only; not release evidence.",
    };
    NSData *data = [NSJSONSerialization dataWithJSONObject:document options:NSJSONWritingPrettyPrinted error:nil];
    return [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] ?: @"{}";
}

- (void)copyEvidence {
    UIPasteboard.generalPasteboard.string = self.evidenceView.text;
}

@end

@interface PRAppDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic, strong) UIWindow *window;
@end

@implementation PRAppDelegate
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    (void)application;
    (void)options;
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    PRIntegrationViewController *controller = [[PRIntegrationViewController alloc] init];
    self.window.rootViewController = [[UINavigationController alloc] initWithRootViewController:controller];
    [self.window makeKeyAndVisible];
    return YES;
}
@end

int main(int argc, char *argv[]) {
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(PRAppDelegate.class));
    }
}
