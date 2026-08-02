package com.app.surveillance

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.navigation.NavHostController
import androidx.navigation.compose.rememberNavController
import com.app.surveillance.Utils.Navigation.AppNavGraph
import com.google.firebase.messaging.FirebaseMessaging
import android.content.Intent
import android.net.Uri
import androidx.compose.material3.MaterialTheme
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

class MainActivity : ComponentActivity() {
    private var rootNavController: NavHostController? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        
        // Request runtime notification permission for Android 13+ (API 33+)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 101)
            }
        }
        
        // Fetch FCM token for device notifications
        FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
            if (!task.isSuccessful) {
                Log.w("MainActivity", "Fetching FCM registration token failed", task.exception)
                return@addOnCompleteListener
            }
            val token = task.result
            Log.d("MainActivity", "FCM Registration Token: $token")
            println("FCM Registration Token: $token")
        }

        // Process deep link from notification extras before loading UI
        processNotificationIntent(intent)

        setContent {
            MaterialTheme {
                val navController = rememberNavController()
                rootNavController = navController
                AppNavGraph(navController = navController)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        processNotificationIntent(intent)
        super.onNewIntent(intent)
        setIntent(intent) // Ensure the activity's intent is updated
        rootNavController?.handleDeepLink(intent)
    }

    private fun processNotificationIntent(intent: Intent?) {
        if (intent == null) return
        val extras = intent.extras
        if (extras != null && extras.containsKey("deep_link")) {
            val deepLink = extras.getString("deep_link")
            if (!deepLink.isNullOrBlank()) {
                Log.d("MainActivity", "Found deep link in notification extras: $deepLink")
                intent.data = Uri.parse(deepLink)
            }
        }
    }
}
