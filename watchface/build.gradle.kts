// Resource-only Watch Face Format APK: no Kotlin/Java code (android:hasCode="false").
plugins {
    id("com.android.application")
}

android {
    namespace = "net.interstellarai.catscape"
    compileSdk = 37

    defaultConfig {
        applicationId = "net.interstellarai.catscape"
        // WFF v5 needs Wear OS 7 (API 37), which is what the Pixel Watch 5 ships with. See DECISIONS.md.
        minSdk = 37
        targetSdk = 37
        versionCode = 1
        versionName = "1.0.0"
    }

    buildTypes {
        debug {
            isMinifyEnabled = true
        }
        release {
            isMinifyEnabled = true
            // Never shrink resources: WFF references drawables by name from res/raw/watchface.xml,
            // which the resource shrinker cannot see.
            isShrinkResources = false
            // Sideloaded personal build; replace with a real signing config before any store upload.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}
