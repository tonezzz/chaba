plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "dev.chaba.phone"
    compileSdk = 35

    defaultConfig {
        applicationId = "dev.chaba.phone"
        minSdk = 28
        targetSdk = 34
        versionCode = 10
        versionName = "0.8.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
        debug {
            applicationIdSuffix = ".debug"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { buildConfig = true }

    // Secrets come from ~/.gradle/gradle.properties or env — never committed.
    val adaKey = providers.gradleProperty("ADA_API_KEY")
        .orElse(providers.environmentVariable("ADA_API_KEY"))
        .orElse("")
        .get()
    val deviceId = providers.gradleProperty("DEVICE_ID")
        .orElse(providers.environmentVariable("DEVICE_ID"))
        .orElse("chaba-phone-pilot")
        .get()
    val adaKeyKk = providers.gradleProperty("ADA_API_KEY_KK")
        .orElse(providers.environmentVariable("ADA_API_KEY_KK"))
        .orElse("")
        .get()
    val adaKeyDev = providers.gradleProperty("ADA_API_KEY_DEV")
        .orElse(providers.environmentVariable("ADA_API_KEY_DEV"))
        .orElse("")
        .get()
    val adaKeyGuest = providers.gradleProperty("ADA_API_KEY_GUEST")
        .orElse(providers.environmentVariable("ADA_API_KEY_GUEST"))
        .orElse("")
        .get()
    val porcupineKey = providers.gradleProperty("PORCUPINE_KEY")
        .orElse(providers.environmentVariable("PORCUPINE_KEY"))
        .orElse("")
        .get()
    defaultConfig {
        buildConfigField("String", "ADA_API_KEY", "\"$adaKey\"")
        buildConfigField("String", "ADA_API_KEY_CHABA", "\"$adaKey\"")
        buildConfigField("String", "ADA_API_KEY_KK", "\"$adaKeyKk\"")
        buildConfigField("String", "ADA_API_KEY_DEV", "\"$adaKeyDev\"")
        buildConfigField("String", "ADA_API_KEY_GUEST", "\"$adaKeyGuest\"")
        buildConfigField("String", "DEVICE_ID", "\"$deviceId\"")
        buildConfigField("String", "PORCUPINE_KEY", "\"$porcupineKey\"")
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")
    implementation("androidx.lifecycle:lifecycle-service:2.8.7")
    implementation("androidx.lifecycle:lifecycle-process:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.biometric:biometric:1.1.0")
    implementation("androidx.fragment:fragment:1.8.5")
    implementation("androidx.camera:camera-camera2:1.3.4")
    implementation("androidx.camera:camera-lifecycle:1.3.4")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("ai.picovoice:porcupine-android:3.0.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.json:json:20240303")
}
