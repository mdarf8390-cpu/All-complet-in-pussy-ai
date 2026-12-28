package com.arafat.ayesha.remote

import android.content.Context
import org.json.JSONObject
import java.net.URL
import kotlin.random.Random

/** মজা, গল্প, খেলা, শেখা, খবর — ফোনেই চলে, AI থাকলে আরও ভালো। */
object Fun {
    private val jokes = listOf(
        "শিক্ষক: বলো তো, পানিতে লেবু চিপলে কী হয়? ছাত্র: স্যার, লেবু ভিজে যায়!",
        "এক লোক ডাক্তারের কাছে গেল। ডাক্তার বললেন, আপনার বিশ্রাম দরকার। লোকটা বলল, তাহলে বিলটা পরে দিই?",
        "বন্ধু: তোর ফোনের ব্যাটারি এত তাড়াতাড়ি শেষ হয় কেন? আমি: কারণ আয়েশা সবসময় আমার কথা শোনে!",
        "মা: পড়তে বসো। ছেলে: মা, বইটা আমাকে দেখছে, আমি বইটাকে দেখছি — দুজনেই চুপ!"
    )
    private val stories = listOf(
        "এক ছিল ছোট্ট পাখি, নাম টুনি। সে প্রতিদিন ভোরে গান গাইতো। একদিন ঝড়ে তার বাসা ভেঙে গেল। সব পাখি মিলে নতুন বাসা বানিয়ে দিল। টুনি বুঝলো, বন্ধুরা থাকলে কোনো ঝড়ই বড় নয়।",
        "এক গ্রামে ছিল এক বুড়ো দাদু, যিনি প্রতিদিন একটা করে গাছ লাগাতেন। লোকে হাসতো। দশ বছর পর গ্রামটা সবুজে ভরে গেল, আর সবাই দাদুর ছায়ায় বসে গল্প করতো।"
    )
    private val words = listOf(
        "আপেল মানে Apple", "বই মানে Book", "পানি মানে Water",
        "বন্ধু মানে Friend", "সকাল মানে Morning", "ভালোবাসা মানে Love",
        "স্কুল মানে School", "বাড়ি মানে Home"
    )
    @Volatile var guessingNumber: Int = -1

    fun joke() = jokes.random()
    fun story() = stories.random()
    fun learnWord() = "আজকের শব্দ শেখো: " + words.random() + "। আমার সাথে বলো তো!"
    fun practice(ctx: Context, text: String): String =
        HelpBox.chat(ctx, "আমার সাথে বাংলা-ইংরেজি অনুশীলন করো, সহজ করে: $text")

    fun guessGame(text: String): String {
        val num = text.filter { it.isDigit() }.toIntOrNull()
        if (guessingNumber < 0 || num == null) {
            guessingNumber = Random.nextInt(1, 21)
            return "খেলা শুরু! আমি ১ থেকে ২০-এর মধ্যে একটা সংখ্যা ভেবেছি। বলো তো কত?"
        }
        return when {
            num == guessingNumber -> { guessingNumber = -1
                "ঠিক ধরেছো! তুমি জিতলে! 🎉 আবার খেলতে ‘খেলা’ বলো।" }
            num < guessingNumber -> "আরেকটু বড় সংখ্যা বলো।"
            else -> "আরেকটু ছোট সংখ্যা বলো।"
        }
    }

    fun news(ctx: Context): String {
        // ফ্রি RSS থেকে শিরোনাম; না পেলে হেল্প বক্স
        return try {
            val xml = URL("https://www.prothomalo.com/feed").readText()
            val titles = Regex("<title>(?:<!\\[CDATA\\[)?([^<\\]]+)")
                .findAll(xml).map { it.groupValues[1].trim() }
                .filter { it.length > 12 }.take(4).toList()
            if (titles.isEmpty()) throw RuntimeException("empty")
            "আজকের খবর: " + titles.joinToString("। ")
        } catch (e: Exception) {
            HelpBox.chat(ctx, "আজকের বাংলাদেশের গুরুত্বপূর্ণ খবর সহজ বাংলায় বলো")
        }
    }

    fun price(ctx: Context, text: String): String =
        HelpBox.chat(ctx, "এটার দাম কত হতে পারে সহজ বাংলায় বলো: $text")
}
