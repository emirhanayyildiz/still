import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// Release signing comes from app/android/key.properties (gitignored), which points at a keystore
// outside the repo, e.g. ~/.config/timetrack/app-release.jks. See app/README.md.
val keyProperties = Properties().apply {
    val f = rootProject.file("key.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
val hasReleaseKey = keyProperties.getProperty("storeFile") != null

android {
    namespace = "dev.timetrack.app"
    // 36 for CameraX 1.6 (mobile_scanner); targetSdk stays 35, so runtime behaviour is unchanged.
    compileSdk = 36
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "dev.timetrack.app"
        minSdk = 29
        targetSdk = 35
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        if (hasReleaseKey) {
            create("release") {
                storeFile = file(keyProperties.getProperty("storeFile").replaceFirst("~", System.getProperty("user.home")))
                storePassword = keyProperties.getProperty("storePassword")
                keyAlias = keyProperties.getProperty("keyAlias")
                keyPassword = keyProperties.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // Never fall back to the debug key: a later switch of signing key forces an uninstall,
            // which deletes the events still waiting on the phone.
            if (hasReleaseKey) signingConfig = signingConfigs.getByName("release")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

if (!hasReleaseKey && gradle.startParameter.taskNames.any { it.contains("Release") }) {
    throw GradleException("app/android/key.properties is missing: create the release keystore first (see app/README.md)")
}

dependencies {
    implementation("androidx.work:work-runtime-ktx:2.11.2")
    testImplementation("junit:junit:4.13.2")
    // android.jar stubs org.json in JVM unit tests; use the real implementation there.
    testImplementation("org.json:json:20250517")
    // Android's own crypto provider, so the cipher name the phone uses is tested too.
    testImplementation("org.conscrypt:conscrypt-openjdk-uber:2.5.2")
}
