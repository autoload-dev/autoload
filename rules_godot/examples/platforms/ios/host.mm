#import <UIKit/UIKit.h>

// The iOS template SDL hooks query the host's device family.
extern "C" bool SDL_IsIPad() {
  return UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad;
}

extern "C" bool SDL_IsAppleTV() {
  return UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomTV;
}

void godot_apple_embedded_plugins_initialize() {
  NSBundle *bundle = NSBundle.mainBundle;
  NSString *marker = [bundle pathForResource:@"marker" ofType:@"txt" inDirectory:@"Probe.bundle"];
  NSString *value = marker ? [NSString stringWithContentsOfFile:marker
                                                       encoding:NSUTF8StringEncoding
                                                          error:nullptr]
                           : nil;
  if (![value isEqualToString:@"transitive-extension-resource\n"]) {
    NSLog(@"Rules Godot probe is missing the transitive extension resource");
    abort();
  }
}

void godot_apple_embedded_plugins_deinitialize() {}
