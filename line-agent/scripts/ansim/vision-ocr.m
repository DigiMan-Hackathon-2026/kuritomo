#import <Foundation/Foundation.h>
#import <Vision/Vision.h>

// Input is the image on stdin. Neither the image nor the recognized text goes to disk.
int main(void) {
  @autoreleasepool {
    NSData *image = [[NSFileHandle fileHandleWithStandardInput] readDataToEndOfFile];
    if (image.length == 0 || image.length > 5 * 1024 * 1024) return 2;

    VNRecognizeTextRequest *request = [VNRecognizeTextRequest new];
    request.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
    request.recognitionLanguages = @[@"ko-KR", @"ja-JP", @"en-US"];
    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithData:image options:@{}];
    if (![handler performRequests:@[request] error:nil]) return 1;
    for (VNRecognizedTextObservation *observation in request.results) {
      VNRecognizedText *candidate = [observation topCandidates:1].firstObject;
      if (candidate) puts(candidate.string.UTF8String);
    }
  }
  return 0;
}
