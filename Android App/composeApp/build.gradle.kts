import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.google.gms.google-services")
    id("kotlin-parcelize")
    alias(libs.plugins.kotlin.serialization)
}


// Load local.prop
// knfkejfnekrerties
val localProps = Properties()
val propsFile = rootProject.file("local.properties")
if (propsFile.exists()) {
    localProps.load(propsFile.inputStream())
}

val GOOGLE_MAPS_API_KEY: String = localProps.getProperty("GOOGLE_MAPS_API_KEY") ?: ""


android {
    namespace = "com.app.surveillance"
    compileSdk = libs.versions.android.compileSdk.get().toInt()

    defaultConfig {
        applicationId = "com.app.surveillance"
        minSdk = libs.versions.android.minSdk.get().toInt()
        targetSdk = libs.versions.android.targetSdk.get().toInt()
        versionCode = 1
        versionName = "1.2.0"
        buildConfigField("String", "GOOGLE_MAPS_API_KEY", "\"${GOOGLE_MAPS_API_KEY}\"")
    }

    buildFeatures {
        compose = true
        buildConfig = true  // ✅ Enable BuildConfig generation
    }

    // 👇 Add these
    flavorDimensions += "environment"

    productFlavors {
        create("dev") {
            dimension = "environment"
            applicationIdSuffix = ".dev"
            versionNameSuffix = "-dev"
            resValue("string", "app_name", "SSS")
            buildConfigField("String", "BASE_URL", "\"https://api.dev.surveillance.com\"")
            buildConfigField("String", "DEEP_LINK_HOST", "\"dev.surveillance.com\"")
            buildConfigField("Boolean", "IS_DEV_BUILD", "true")
            manifestPlaceholders["deepLinkHost"] = "dev.surveillance.com"
        }
        create("prod") {
            dimension = "environment"
            resValue("string", "app_name", "SSS")
            buildConfigField("String", "BASE_URL", "\"https://api.surveillance.com\"")
            buildConfigField("String", "DEEP_LINK_HOST", "\"surveillance.com\"")
            buildConfigField("Boolean", "IS_DEV_BUILD", "false")
            manifestPlaceholders["deepLinkHost"] = "surveillance.com"
        }
    }

    buildTypes {
        getByName("debug") {
            isMinifyEnabled = false
        }
        getByName("release") {
            isMinifyEnabled = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }
}


dependencies {
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.6.2")
    implementation(libs.androidx.navigation.compose)
    implementation(project(":shared"))
    implementation(libs.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.play.services.location)
    implementation(libs.places)
    implementation(libs.androidx.runtime.livedata)
    debugImplementation(libs.androidx.compose.ui.tooling)
    implementation("androidx.navigation:navigation-compose:2.6.0")

    implementation(libs.androidx.material3.v130)

    // Ktor dependencies
    implementation("io.ktor:ktor-client-core:2.3.7")
    implementation("io.ktor:ktor-client-android:2.3.7")
    implementation("io.ktor:ktor-client-content-negotiation:2.3.7")
    implementation("io.ktor:ktor-serialization-kotlinx-json:2.3.7")
    implementation("io.ktor:ktor-client-logging:2.3.7")

    // Logging
    implementation("org.slf4j:slf4j-api:2.0.9")
    implementation("org.slf4j:slf4j-simple:2.0.9")

    // Voice control
    implementation("dev.theolm.record:record-core:0.3.0")
//    implementation("androidx.media3:media3-exoplayer:1.2.1") // for playback
//    implementation("androidx.media3:media3-ui:1.2.1")
//    implementation("androidx.media3:media3-common:1.2.1")

    val media3_version = "1.9.0"

    implementation("androidx.media3:media3-exoplayer:$media3_version")
    implementation("androidx.media3:media3-ui:$media3_version")
    implementation("androidx.media3:media3-common:$media3_version")
    implementation("androidx.media3:media3-transformer:$media3_version")
    implementation("androidx.media3:media3-effect:$media3_version")      // Required for Presentation, Crop, Rotate, etc.
    // Kotlinx Serialization
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.5.0")

    // Video box
    implementation ("com.pierfrancescosoffritti.androidyoutubeplayer:core:12.1.2")

    implementation("androidx.compose.material:material-icons-extended")

    implementation("androidx.compose.foundation:foundation:1.6.1")

    // Mobile FFmpeg for video compression (min version - smallest size)
    //implementation("com.arthenica:ffmpeg-kit-full:5.1")
    //implementation("com.arthenica:ffmpeg-kit-full:6.0-2")
    //implementation("com.arthenica.mobileffmpeg:mobile-ffmpeg-full:4.4")
    //implementation("com.arthenica.mobileffmpeg:mobile-ffmpeg-full:4.4")

    //other alternative for video compression
    //implementation("com.github.AbedElazizShe:LightCompressor:1.3.2")

    // Kamel image loading (explicit — used for LocalKamelConfig in MainActivity)
    implementation("media.kamel:kamel-image:0.9.5")

    //OKIO
    implementation("com.squareup.okio:okio:3.6.0")

    // 🔹 AWS SDK for Android (S3 Upload)

    implementation("com.amazonaws:aws-android-sdk-core:2.74.0")         // 🔹 Core AWS SDK
    implementation("com.amazonaws:aws-android-sdk-s3:2.74.0")           // 🔹 S3 client and TransferUtility

    //Maps
    implementation("com.google.maps.android:maps-compose:4.3.2")
    implementation("com.google.android.gms:play-services-maps:18.2.0")

    // Coil Image Loading Library
    implementation("io.coil-kt:coil-compose:2.6.0")


    implementation("com.pierfrancescosoffritti.androidyoutubeplayer:core:13.0.0")

    //google oauth
    implementation("com.google.android.gms:play-services-auth:21.0.0")
    implementation("com.google.firebase:firebase-auth:22.3.1")
    implementation("com.facebook.android:facebook-login:16.3.0")

    //FCM
    implementation(platform("com.google.firebase:firebase-bom:33.1.2"))
    implementation("com.google.firebase:firebase-messaging")

    // Koin
    implementation(libs.koin.android)
    implementation(libs.koin.compose)

    // Razorpay
    implementation("com.razorpay:checkout:1.6.40")
    implementation("org.jetbrains.kotlinx:kotlinx-datetime:0.6.0")

    // Lottie
    implementation("com.airbnb.android:lottie-compose:6.4.0")
}