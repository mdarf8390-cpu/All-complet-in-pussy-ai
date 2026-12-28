package com.arafat.ayesha.remote

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.MediaStore
import android.provider.Settings

/**
 * Actions on the PHONE itself (SKELETON helper for the true APK).
 *
 * Confirmation rule: nothing sends or calls by itself. Every function
 * here only *opens* the relevant app prefilled (WhatsApp chat, dialer,
 * SMS composer, share sheet) -- Arafat presses the final send/call
 * button. The UI must still show a confirmation dialog ("WhatsApp-এ
 * অমুককে এই লেখা পাঠাতে খুলবো?") before calling these, matching the
 * PWA behaviour in remote/static/index.html.
 *
 * Deliberately ACTION_DIAL, not ACTION_CALL: dialing needs no
 * permission and he confirms in the dialer. Direct calling would need
 * the dangerous CALL_PHONE permission -- do not add it.
 *
 * Each function returns true if an app was opened, false if none could
 * handle it (caller shows an honest Bengali fallback message).
 */
object PhoneActions {

    /** Open WhatsApp chat with [message] prefilled; he presses send. */
    fun openWhatsApp(context: Context, number: String, message: String = ""): Boolean {
        val digits = internationalDigits(number)
        if (digits.isEmpty()) return false
        val url = buildString {
            append("https://wa.me/").append(digits)
            if (message.isNotBlank()) {
                append("?text=").append(Uri.encode(message))
            }
        }
        // Prefer the WhatsApp app; fall back to any browser via wa.me.
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
            .setPackage("com.whatsapp")
        return start(context, intent) ||
            start(context, Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    }

    /** Open the dialer with [number] filled in; he presses call. */
    fun dial(context: Context, number: String): Boolean {
        val cleaned = number.filter { it.isDigit() || it == '+' }
        if (cleaned.isEmpty()) return false
        return start(
            context,
            Intent(Intent.ACTION_DIAL, Uri.parse("tel:$cleaned"))
        )
    }

    /** Open the SMS composer prefilled; he presses send. */
    fun composeSms(context: Context, number: String, message: String = ""): Boolean {
        val cleaned = number.filter { it.isDigit() || it == '+' }
        if (cleaned.isEmpty()) return false
        val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$cleaned"))
            .putExtra("sms_body", message)
        return start(context, intent)
    }

    /** Open the camera app. (Capturing into our own file needs a
     *  FileProvider + EXTRA_OUTPUT -- TODO if photo upload to the PC
     *  is wanted; no CAMERA permission needed for the intent itself.) */
    fun openCamera(context: Context): Boolean =
        start(context, Intent(MediaStore.ACTION_IMAGE_CAPTURE))

    /** Open the gallery/photo picker. */
    fun openGallery(context: Context): Boolean {
        val intent = Intent(Intent.ACTION_PICK).apply {
            type = "image/*"
        }
        return start(context, intent)
    }

    /** Open Android Settings (or a specific screen, e.g.
     *  Settings.ACTION_WIFI_SETTINGS / ACTION_BLUETOOTH_SETTINGS). */
    fun openSettings(
        context: Context,
        action: String = Settings.ACTION_SETTINGS
    ): Boolean = start(context, Intent(action))

    /** System share sheet with [text]. */
    fun shareText(context: Context, text: String): Boolean {
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, text)
        }
        return start(
            context,
            Intent.createChooser(intent, "শেয়ার করো")
        )
    }

    /** Open another app by package name, e.g. "com.whatsapp".
     *  Returns false if it is not installed. Note: Android 11+
     *  package-visibility rules may require a <queries> entry in the
     *  manifest for specific packages -- TODO when wiring this up. */
    fun openAppByPackage(context: Context, packageName: String): Boolean {
        val intent = context.packageManager
            .getLaunchIntentForPackage(packageName) ?: return false
        return start(context, intent)
    }

    /** "01xxxxxxxxx" -> "8801xxxxxxxxx" for wa.me (Bangladesh default). */
    private fun internationalDigits(number: String): String {
        val digits = number.filter { it.isDigit() }
        return when {
            digits.startsWith("880") -> digits
            digits.startsWith("01") && digits.length == 11 -> "880" + digits.drop(1)
            else -> digits
        }
    }

    private fun start(context: Context, intent: Intent): Boolean = try {
        // Needed when called from the foreground service (non-Activity).
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(intent)
        true
    } catch (e: ActivityNotFoundException) {
        false
    }
}
