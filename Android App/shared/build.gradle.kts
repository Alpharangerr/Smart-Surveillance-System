import org.jetbrains.kotlin.gradle.ExperimentalKotlinGradlePluginApi
import org.jetbrains.kotlin.gradle.dsl.JvmTarget
import org.jetbrains.kotlin.gradle.plugin.mpp.NativeBuildType

plugins {
    kotlin("multiplatform")
    id("com.android.library")
    id("org.jetbrains.compose")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

@OptIn(org.jetbrains.kotlin.gradle.ExperimentalKotlinGradlePluginApi::class)
kotlin {
    targetHierarchy.default()

    androidTarget {
        compilations.all {
            compilerOptions.configure {
                jvmTarget.set(JvmTarget.JVM_1_8)
            }
        }
    }
    iosX64()
    iosArm64()
    iosSimulatorArm64()

    sourceSets {
        val commonMain by getting {
            dependencies {
                implementation("io.ktor:ktor-client-core:2.3.7")
                implementation("io.ktor:ktor-client-content-negotiation:2.3.7")
                implementation("io.ktor:ktor-serialization-kotlinx-json:2.3.7")
                implementation("io.ktor:ktor-client-logging:2.3.7")
                implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.5.0")
                implementation("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.7.3")
                implementation("io.github.ilyapavlovskii:youtubeplayer-compose:2024.02.25")
                implementation("media.kamel:kamel-image:0.9.5")

                implementation(compose.runtime)
                implementation(compose.foundation)
                implementation(compose.ui)
                implementation(compose.material3)

                // Moko permissions
                implementation("dev.icerock.moko:permissions-compose:0.18.1")

                // Theolem voice control
                implementation("dev.theolm.record:record-core:0.3.0")

                implementation("com.squareup.okio:okio:3.6.0")
                implementation(libs.koin.core)
            }
        }
        val androidMain by getting {
            dependencies {
                implementation(libs.koin.android)
                implementation("io.ktor:ktor-client-android:2.3.7")
                implementation("org.slf4j:slf4j-api:2.0.9")
                implementation("org.slf4j:slf4j-simple:2.0.9")

                //Android specific dependencies main media3 player and its ui components
                implementation("androidx.media3:media3-common:1.3.1")
                implementation("androidx.activity:activity-compose:1.8.2")
                implementation("androidx.media3:media3-exoplayer:1.3.1")
                implementation("androidx.media3:media3-exoplayer-dash:1.3.1")
                implementation("androidx.media3:media3-ui:1.3.1")
                implementation("androidx.media3:media3-session:1.3.1")

                // Theolem voice control
                implementation("dev.theolm.record:record-core:0.3.0")

                //Map
                implementation("com.google.maps.android:maps-compose:6.2.1")
                implementation("com.google.android.libraries.places:places:4.1.0")
                implementation ("com.google.android.gms:play-services-maps:19.0.0")
                implementation("com.google.android.gms:play-services-location:21.0.1")

                implementation("com.squareup.okio:okio:3.6.0")
            }
        }
        val iosX64Main by getting
        val iosArm64Main by getting
        val iosSimulatorArm64Main by getting
    }
}

android {
    namespace = "com.app.shared"
    compileSdk = 35
    defaultConfig {
        minSdk = 24
    }
}
dependencies {
    implementation(libs.play.services.location)
}
