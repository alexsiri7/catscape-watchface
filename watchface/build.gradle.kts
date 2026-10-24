// Resource-only Watch Face Format APK: no Kotlin/Java code (android:hasCode="false").
plugins {
    id("com.android.application")
}

// Play upload key, supplied by CI (.github/workflows/release.yml, from Doppler shared/watchfaces).
// When these are unset (local and PR builds) the release build is left unsigned; it is never
// signed with the debug key, so a misconfigured CI run can't produce a debug-signed bundle.
val releaseKeystore: String? = System.getenv("CATSCAPE_KEYSTORE_FILE")?.takeIf { it.isNotBlank() }

android {
    namespace = "net.interstellarai.catscape"
    compileSdk = 37

    defaultConfig {
        applicationId = "net.interstellarai.catscape"
        // WFF v5 needs Wear OS 7 (API 37), which is what the Pixel Watch 5 ships with. See DECISIONS.md.
        minSdk = 37
        targetSdk = 37
        // CI passes its run number; Play needs every upload to have a higher versionCode.
        versionCode = System.getenv("CATSCAPE_VERSION_CODE")?.toIntOrNull() ?: 1
        versionName = "1.0.0"
    }

    signingConfigs {
        if (releaseKeystore != null) {
            create("release") {
                storeFile = file(releaseKeystore)
                storeType = "pkcs12"
                storePassword = System.getenv("CATSCAPE_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("CATSCAPE_KEY_ALIAS")
                keyPassword = System.getenv("CATSCAPE_KEY_PASSWORD")
            }
        }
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
            signingConfig = if (releaseKeystore != null) signingConfigs.getByName("release") else null
        }
    }
}
