#import <UIKit/UIKit.h>

// The Godot archive delegates these SDL device-family queries to the app.
extern "C" bool SDL_IsIPad() {
  return UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad;
}

extern "C" bool SDL_IsAppleTV() {
  return UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomTV;
}

void godot_apple_embedded_plugins_initialize() {}

void godot_apple_embedded_plugins_deinitialize() {}
