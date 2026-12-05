package org.example.rulesgodot.platform;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.net.Uri;
import net.openid.appauth.RedirectUriReceiverActivity;
import org.godotengine.godot.Godot;
import org.godotengine.godot.plugin.GodotPlugin;
import org.godotengine.godot.plugin.UsedByGodot;

public final class SdkBridge extends GodotPlugin {
    public SdkBridge(Godot godot) {
        super(godot);
    }

    @Override public String getPluginName() {
        return "RulesGodotSdk";
    }

    @UsedByGodot public boolean hasCallback() {
        Activity activity = getActivity();
        Intent callback = new Intent(Intent.ACTION_VIEW, Uri.parse("org.example.rulesgodot.platform.login:/callback"))
            .addCategory(Intent.CATEGORY_BROWSABLE).setPackage(activity.getPackageName());
        ComponentName target = callback.resolveActivity(activity.getPackageManager());
        return target != null && target.getClassName().equals(RedirectUriReceiverActivity.class.getName());
    }
}
