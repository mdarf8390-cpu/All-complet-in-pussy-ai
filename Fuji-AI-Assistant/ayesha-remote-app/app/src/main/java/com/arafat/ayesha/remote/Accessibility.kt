package com.arafat.ayesha.remote

import android.accessibilityservice.AccessibilityService
import android.os.Handler
import android.os.Looper
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

/**
 * "আয়েশা হাত" — আরাফাত Settings থেকে নিজে চালু করলে তবেই
 * অন্য অ্যাপে (WhatsApp ইত্যাদি) ট্যাপ/লেখার কাজ করে।
 */
class AyeshaAccessibilityService : AccessibilityService() {

    override fun onServiceConnected() {
        instance = this
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    override fun onInterrupt() {}

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (pendingWhatsAppSend && event?.packageName == "com.whatsapp") {
            Handler(Looper.getMainLooper()).postDelayed({
                if (clickSendButton()) pendingWhatsAppSend = false
            }, 1600)
        }
        // v2.5: গান — search পেজে প্রথম ফলাফল/play বাটনে ট্যাপ
        val playPkg = pendingPlayPkg
        if (playPkg != null && event?.packageName == playPkg) {
            Handler(Looper.getMainLooper()).postDelayed({ stepPlay() }, 1400)
        }
        // v1.8: যেকোনো মেসেজ অ্যাপে ঢুকে চ্যাট খুলে লিখে পাঠানো
        val pkg = pendingPkg
        if (pkg != null && event?.packageName == pkg) {
            Handler(Looper.getMainLooper()).postDelayed({ stepSend() }, 1200)
        }
    }

    /**
     * ধাপে ধাপে: ১) নামের চ্যাটে ট্যাপ ২) লেখার বাক্সে মেসেজ বসানো
     * ৩) Send ট্যাপ। প্রতিটা event-এ আবার চেষ্টা, সর্বোচ্চ কয়েকবার।
     */
    private fun stepSend() {
        val msg = pendingMsg ?: return
        if (pendingTries++ > 14) { clearPending(); return }
        val root = rootInActiveWindow ?: return
        // লেখার বাক্স পেলে সেখানেই লিখে পাঠাই
        val box = findEditable(root)
        if (box != null) {
            val args = android.os.Bundle()
            args.putCharSequence(
                AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, msg)
            box.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
            Handler(Looper.getMainLooper()).postDelayed({
                if (clickSendButton()) clearPending()
            }, 700)
            return
        }
        // বাক্স নেই মানে চ্যাট তালিকায় আছি — নাম ধরে চ্যাট খুলি
        val target = pendingTarget
        if (!target.isNullOrBlank()) {
            if (clickText(target)) return
            // সার্চ আইকনে ট্যাপ করে নাম লিখে খুঁজি, তারপর ফলাফলে ট্যাপ
            findByDescription(root, "Search") ||
                findByDescription(root, "খুঁজুন")
            Handler(Looper.getMainLooper()).postDelayed({
                val r2 = rootInActiveWindow ?: return@postDelayed
                val search = findEditable(r2)
                if (search != null &&
                    search.text?.toString() != target) {
                    val args = android.os.Bundle()
                    args.putCharSequence(
                        AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                        target)
                    search.performAction(
                        AccessibilityNodeInfo.ACTION_SET_TEXT, args)
                    Handler(Looper.getMainLooper()).postDelayed({
                        clickText(target)
                    }, 900)
                } else clickText(target)
            }, 600)
        }
    }

    /** v2.5: প্রথম গান/ভিডিও ফলাফলে ট্যাপ, না হলে Play বাটনে। */
    private fun stepPlay() {
        if (pendingPlayPkg == null) return
        if (pendingPlayTries++ > 8) { pendingPlayPkg = null; return }
        val root = rootInActiveWindow ?: return
        // ১) স্পষ্ট Play বাটন (watch পেজে থামা থাকলে)
        for (label in listOf("Play", "চালান", "Play video", "ভিডিও চালান")) {
            if (findByDescription(root, label)) { pendingPlayPkg = null; return }
        }
        // ২) প্রথম বড় clickable ফলাফল (উপরের search বার বাদে)
        val h = resources.displayMetrics.heightPixels
        val w = resources.displayMetrics.widthPixels
        var best: AccessibilityNodeInfo? = null
        var bestTop = Int.MAX_VALUE
        fun walk(n: AccessibilityNodeInfo) {
            if (n.isClickable && n.isEnabled) {
                val r = android.graphics.Rect(); n.getBoundsInScreen(r)
                val label = (n.text?.toString() ?: "") + " " +
                    (n.contentDescription?.toString() ?: "")
                val skip = listOf("Search", "খুঁজুন", "Home", "হোম",
                    "Shorts", "Subscriptions", "Library", "You",
                    "Create", "Notifications", "Cast", "More options",
                    "আরও", "Filter", "ফিল্টার").any {
                        label.contains(it, true) }
                if (!skip && r.top > h / 6 && r.width() > w * 2 / 5 &&
                    r.height() > 60 && r.top < bestTop) {
                    best = n; bestTop = r.top
                }
            }
            for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it) }
        }
        walk(root)
        val node = best ?: return
        val r = android.graphics.Rect(); node.getBoundsInScreen(r)
        val tapped = node.performAction(AccessibilityNodeInfo.ACTION_CLICK) ||
            tapAt(r.centerX().toFloat(), r.centerY().toFloat())
        if (tapped) {
            // ট্যাপের পর watch পেজে play দরকার হলে আরেক ধাপ
            Handler(Looper.getMainLooper()).postDelayed({
                val r2 = rootInActiveWindow
                if (r2 != null) for (label in listOf("Play", "চালান"))
                    if (findByDescription(r2, label)) break
                pendingPlayPkg = null
            }, 1800)
        }
    }

    fun stepPlayPublic() = stepPlay()

    private fun tapAt(x: Float, y: Float): Boolean {
        return try {
            val path = android.graphics.Path().apply { moveTo(x, y) }
            val gesture = android.accessibilityservice.GestureDescription
                .Builder()
                .addStroke(android.accessibilityservice.GestureDescription
                    .StrokeDescription(path, 0, 80)).build()
            dispatchGesture(gesture, null, null)
        } catch (e: Exception) { false }
    }

    private fun findEditable(node: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        if (node.isEditable && node.isEnabled) return node
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            findEditable(child)?.let { return it }
        }
        return null
    }

    private fun clearPending() {
        pendingPkg = null; pendingTarget = null
        pendingMsg = null; pendingTries = 0
    }

    fun readScreen(): String {
        val root = rootInActiveWindow ?: return "স্ক্রিন পড়তে পারলাম না।"
        val sb = StringBuilder()
        fun walk(n: AccessibilityNodeInfo) {
            n.text?.let { if (it.isNotBlank()) sb.append(it).append("। ") }
            for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it) }
        }
        walk(root)
        val text = sb.toString().trim()
        return if (text.isBlank()) "স্ক্রিনে পড়ার মতো লেখা পেলাম না।"
        else "স্ক্রিনে আছে: " + text.take(600)
    }

    fun screenshot(): String {
        if (android.os.Build.VERSION.SDK_INT < 30)
            return "এই ফোনে স্ক্রিনশটের ব্যবস্থা নেই।"
        takeScreenshot(android.view.Display.DEFAULT_DISPLAY,
            java.util.concurrent.Executors.newSingleThreadExecutor(),
            object : TakeScreenshotCallback {
                override fun onSuccess(result: ScreenshotResult) {}
                override fun onFailure(errorCode: Int) {}
            })
        return "স্ক্রিনশট নিয়ে নিলাম।"
    }

    /** v2.5 স্ক্রিন কন্ট্রোল: scroll up/down, মাঝখানে/নামে click, type। */
    fun scroll(down: Boolean): Boolean {
        val dm = resources.displayMetrics
        val x = dm.widthPixels / 2f
        val y1 = dm.heightPixels * if (down) 0.75f else 0.30f
        val y2 = dm.heightPixels * if (down) 0.30f else 0.75f
        return try {
            val path = android.graphics.Path().apply {
                moveTo(x, y1); lineTo(x, y2) }
            dispatchGesture(android.accessibilityservice.GestureDescription
                .Builder().addStroke(android.accessibilityservice
                    .GestureDescription.StrokeDescription(path, 0, 350))
                .build(), null, null)
        } catch (e: Exception) { false }
    }
    fun swipe(left: Boolean): Boolean {
        val dm = resources.displayMetrics
        val y = dm.heightPixels / 2f
        val x1 = dm.widthPixels * if (left) 0.82f else 0.18f
        val x2 = dm.widthPixels * if (left) 0.18f else 0.82f
        return try {
            val path = android.graphics.Path().apply {
                moveTo(x1, y); lineTo(x2, y) }
            dispatchGesture(android.accessibilityservice.GestureDescription
                .Builder().addStroke(android.accessibilityservice
                    .GestureDescription.StrokeDescription(path, 0, 320))
                .build(), null, null)
        } catch (e: Exception) { false }
    }
    fun tapCenter(): Boolean {
        val dm = resources.displayMetrics
        return tapAt(dm.widthPixels / 2f, dm.heightPixels / 2f)
    }
    fun typeText(text: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val box = findEditable(root) ?: return false
        val args = android.os.Bundle()
        args.putCharSequence(
            AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        return box.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
    }

    fun goHome() = performGlobalAction(GLOBAL_ACTION_HOME)
    fun lockScreen(): Boolean =
        if (android.os.Build.VERSION.SDK_INT >= 28)
            performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN) else false
    fun goBack() = performGlobalAction(GLOBAL_ACTION_BACK)
    fun recents() = performGlobalAction(GLOBAL_ACTION_RECENTS)
    fun notifications() = performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS)
    fun quickSettings() = performGlobalAction(GLOBAL_ACTION_QUICK_SETTINGS)
    fun powerDialog() = performGlobalAction(GLOBAL_ACTION_POWER_DIALOG)

    /** স্ক্রিনে লেখা দেখে ট্যাপ করে। */
    fun clickText(text: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val nodes = root.findAccessibilityNodeInfosByText(text)
        for (node in nodes) {
            var n: AccessibilityNodeInfo? = node
            while (n != null) {
                if (n.isClickable) return n.performAction(
                    AccessibilityNodeInfo.ACTION_CLICK)
                n = n.parent
            }
        }
        return false
    }

    private fun clickSendButton(): Boolean {
        val root = rootInActiveWindow ?: return false
        // WhatsApp send বাটনের description সাধারণত "Send"
        for (label in listOf("Send", "পাঠান", "পাঠাও", "Send message")) {
            val nodes = root.findAccessibilityNodeInfosByText(label)
            for (node in nodes) {
                if (node.isClickable &&
                    node.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true
            }
        }
        return findByDescription(root, "Send") ||
            findByDescription(root, "পাঠান")
    }

    private fun findByDescription(node: AccessibilityNodeInfo, desc: String): Boolean {
        if (node.contentDescription?.toString()?.contains(desc, true) == true &&
            node.isClickable) {
            return node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            if (findByDescription(child, desc)) return true
        }
        return false
    }

    companion object {
        @Volatile var instance: AyeshaAccessibilityService? = null
        @Volatile var pendingWhatsAppSend: Boolean = false
        @Volatile var pendingPkg: String? = null
        @Volatile var pendingTarget: String? = null
        @Volatile var pendingMsg: String? = null
        @Volatile var pendingTries: Int = 0
        @Volatile var pendingPlayPkg: String? = null
        @Volatile var pendingPlayTries: Int = 0

        fun queuePlay(pkg: String) {
            pendingPlayPkg = pkg; pendingPlayTries = 0
            // event না এলেও নিজে চেষ্টা শুরু করি
            instance?.let { svc ->
                Handler(Looper.getMainLooper()).postDelayed(
                    { svc.stepPlayPublic() }, 1600)
            }
        }

        fun queueMessage(pkg: String, target: String, msg: String) {
            pendingPkg = pkg; pendingTarget = target
            pendingMsg = msg; pendingTries = 0
        }
    }
}
