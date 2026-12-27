# 万能通知 Android 客户端 ProGuard 规则
# 当前 release 构建 isMinifyEnabled=false，以下规则为将来开启混淆时保留。

# kotlinx.serialization
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.AnnotationsKt
-keepclassmembers class kotlinx.serialization.json.** {
    *** Companion;
}
-keepclasseswithmembers class kotlinx.serialization.json.** {
    kotlinx.serialization.KSerializer serializer(...);
}
-keep,includedescriptorclasses class com.universalnotice.app.data.**$$serializer { *; }
-keepclassmembers class com.universalnotice.app.data.** {
    *** Companion;
}
-keepclasseswithmembers class com.universalnotice.app.data.** {
    kotlinx.serialization.KSerializer serializer(...);
}

# OkHttp
-dontwarn okhttp3.**
-dontwarn okio.**
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**
