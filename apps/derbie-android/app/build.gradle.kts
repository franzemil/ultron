plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "ai.derbie.panel"
    compileSdk = 36

    defaultConfig {
        applicationId = "ai.derbie.panel"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"

        val fake = (project.findProperty("fakeTransport") as String?) ?: "false"
        buildConfigField("boolean", "FAKE_TRANSPORT", fake)
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}
