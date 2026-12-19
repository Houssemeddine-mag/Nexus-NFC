plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.nexustag.lab"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.nexustag.lab"
        minSdk = 26          // NFC Reader Mode + modern BT APIs
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
    }
    buildTypes {
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    // No AndroidX needed for this skeleton: framework APIs only (NFC, BT, sockets, org.json).
}
