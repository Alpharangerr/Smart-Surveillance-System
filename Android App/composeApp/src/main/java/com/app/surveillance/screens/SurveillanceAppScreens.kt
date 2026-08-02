package com.app.surveillance.screens

import android.content.Context
import android.util.Log
import android.widget.Toast
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Velocity
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.NavController
import coil.compose.AsyncImage
import io.ktor.client.*
import io.ktor.client.call.*
import io.ktor.client.plugins.contentnegotiation.*
import io.ktor.client.request.*
import io.ktor.serialization.kotlinx.json.*
import kotlinx.coroutines.delay
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import androidx.activity.compose.BackHandler
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

@Composable
fun CameraIdScreen(navController: NavController) {
    val context = LocalContext.current
    val sharedPref = remember { context.getSharedPreferences("surveillance_prefs", Context.MODE_PRIVATE) }
    
    var cameraId by remember { mutableStateOf(sharedPref.getString("camera_id", "128") ?: "128") }
    var refreshInterval by remember { mutableStateOf(sharedPref.getString("refresh_interval", "10") ?: "10") }
    
    var inputCameraId by remember { mutableStateOf(TextFieldValue(cameraId)) }
    var inputInterval by remember { mutableStateOf(TextFieldValue(refreshInterval)) }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF0F172A)), // Modern dark theme matching desktop app console
        contentAlignment = Alignment.Center
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            modifier = Modifier.padding(24.dp)
        ) {
            Text(
                text = "Enter CameraID",
                fontSize = 22.sp,
                fontWeight = FontWeight.Bold,
                color = Color.White,
                modifier = Modifier.padding(bottom = 8.dp)
            )

            OutlinedTextField(
                value = inputCameraId,
                onValueChange = { inputCameraId = it },
                textStyle = LocalTextStyle.current.copy(color = Color.White, fontSize = 18.sp, textAlign = TextAlign.Center),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = Color(0xFF38BDF8),
                    unfocusedBorderColor = Color(0xFF475569),
                    cursorColor = Color(0xFF38BDF8)
                ),
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier.fillMaxWidth(0.8f)
            )

            Spacer(modifier = Modifier.height(16.dp))

            Text(
                text = "Refresh Interval (seconds)",
                fontSize = 22.sp,
                fontWeight = FontWeight.Bold,
                color = Color.White,
                modifier = Modifier.padding(bottom = 8.dp)
            )

            OutlinedTextField(
                value = inputInterval,
                onValueChange = { inputInterval = it },
                textStyle = LocalTextStyle.current.copy(color = Color.White, fontSize = 18.sp, textAlign = TextAlign.Center),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = Color(0xFF38BDF8),
                    unfocusedBorderColor = Color(0xFF475569),
                    cursorColor = Color(0xFF38BDF8)
                ),
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier.fillMaxWidth(0.8f)
            )

            Spacer(modifier = Modifier.height(24.dp))

            Button(
                onClick = {
                    val trimmedId = inputCameraId.text.trim()
                    val trimmedInterval = inputInterval.text.trim()
                    val intervalInt = trimmedInterval.toIntOrNull()
                    
                    if (trimmedId.isEmpty()) {
                        Toast.makeText(context, "Please enter a valid Camera ID", Toast.LENGTH_SHORT).show()
                    } else if (intervalInt == null || intervalInt <= 0) {
                        Toast.makeText(context, "Please enter a valid interval in seconds (> 0)", Toast.LENGTH_SHORT).show()
                    } else {
                        cameraId = trimmedId
                        refreshInterval = trimmedInterval
                        sharedPref.edit().apply {
                            putString("camera_id", trimmedId)
                            putString("refresh_interval", trimmedInterval)
                            apply()
                        }
                        Toast.makeText(context, "Settings Saved!", Toast.LENGTH_SHORT).show()
                    }
                },
                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF0EA5E9)),
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier.fillMaxWidth(0.8f)
            ) {
                Text("Save", color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
            }

            Spacer(modifier = Modifier.height(20.dp))

            Button(
                onClick = {
                    navController.navigate("sessions")
                },
                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF10B981)),
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier.fillMaxWidth(0.8f)
            ) {
                Text("See Sessions", color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

@Serializable
data class AlertPayload(
    val _id: String,
    val cameraId: String,
    val alertType: String,
    val score: Int,
    val description: String,
    val imageUrl: String? = null,
    val createdAt: String
)

@Serializable
data class AlertsResponse(
    val success: Boolean,
    val count: Int,
    val payload: List<AlertPayload>
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SessionScreen(navController: NavController) {
    val context = LocalContext.current
    val sharedPref = remember { context.getSharedPreferences("surveillance_prefs", Context.MODE_PRIVATE) }
    val cameraId = remember { sharedPref.getString("camera_id", "128") ?: "128" }
    val refreshIntervalStr = remember { sharedPref.getString("refresh_interval", "10") ?: "10" }
    val refreshIntervalMs = remember { (refreshIntervalStr.toIntOrNull() ?: 10) * 1000L }

    var isLoading by remember { mutableStateOf(true) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var alertsList by remember { mutableStateOf<List<AlertPayload>>(emptyList()) }
    var refreshTrigger by remember { mutableStateOf(0) }
    var selectedAlert by remember { mutableStateOf<AlertPayload?>(null) }

    val lazyListState = rememberLazyListState()
    var dragAmount by remember { mutableStateOf(0f) }

    val client = remember {
        HttpClient {
            install(ContentNegotiation) {
                json(Json {
                    ignoreUnknownKeys = true
                    coerceInputValues = true
                })
            }
        }
    }

    val nestedScrollConnection = remember {
        object : NestedScrollConnection {
            override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
                // If pulling down at the very top of the list
                if (available.y > 0 && lazyListState.firstVisibleItemIndex == 0 && lazyListState.firstVisibleItemScrollOffset == 0) {
                    dragAmount = (dragAmount + available.y).coerceAtMost(400f)
                    return Offset(0f, available.y)
                }
                // If scrolling up while we still have pull drag offset
                if (available.y < 0 && dragAmount > 0f) {
                    dragAmount = (dragAmount + available.y).coerceAtLeast(0f)
                    return Offset(0f, available.y)
                }
                return Offset.Zero
            }

            override suspend fun onPostFling(consumed: Velocity, available: Velocity): Velocity {
                if (dragAmount >= 250f) {
                    refreshTrigger++
                }
                dragAmount = 0f
                return Velocity.Zero
            }
        }
    }

    LaunchedEffect(cameraId, refreshTrigger) {
        while (true) {
            if (alertsList.isEmpty()) {
                isLoading = true
            }
            errorMessage = null
            try {
                val url = "https://cctv-final-backend.onrender.com/api/v1/alerts?cameraId=$cameraId"
                Log.d("SurveillanceAppLogger", "API Called: Fetching alerts for Camera ID: $cameraId from URL: $url")
                
                val response: AlertsResponse = client.get(url).body()
                if (response.success) {
                    alertsList = response.payload
                    Log.d("SurveillanceAppLogger", "API Response Success: Count = ${response.count}, Payload = ${response.payload}")
                } else {
                    errorMessage = "Failed to load alerts from server"
                    Log.e("SurveillanceAppLogger", "API Response Error: success = false, message = $errorMessage")
                }
            } catch (e: Exception) {
                if (alertsList.isEmpty()) {
                    errorMessage = e.message ?: "Network error occurred"
                }
                Log.e("SurveillanceAppLogger", "API Network Exception: ${e.message}", e)
            } finally {
                isLoading = false
            }
            delay(refreshIntervalMs) // Fetch periodically using dynamically configured interval while open
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Camera $cameraId Sessions", color = Color.White, fontWeight = FontWeight.Bold) },
                navigationIcon = {
                    IconButton(onClick = { navController.popBackStack() }) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Back", tint = Color.White)
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color(0xFF0F172A))
            )
        },
        containerColor = Color(0xFF0B1329) // Rich dark background
    ) { paddingValues ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .nestedScroll(nestedScrollConnection),
            contentAlignment = Alignment.Center
        ) {
            if (isLoading && alertsList.isEmpty()) {
                CircularProgressIndicator(color = Color(0xFF38BDF8))
            } else if (errorMessage != null && alertsList.isEmpty()) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.padding(16.dp)) {
                    Text(
                        text = errorMessage ?: "Unknown Error",
                        color = Color(0xFFF43F5E),
                        fontSize = 16.sp,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.padding(bottom = 16.dp)
                    )
                    Button(
                        onClick = {
                            refreshTrigger++
                        },
                        colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF38BDF8))
                    ) {
                        Text("Retry", color = Color.White)
                    }
                }
            } else if (alertsList.isEmpty()) {
                Text(
                    text = "No sessions found for Camera ID $cameraId",
                    color = Color.White,
                    fontSize = 18.sp,
                    textAlign = TextAlign.Center
                )
            } else {
                LazyColumn(
                    state = lazyListState,
                    contentPadding = PaddingValues(16.dp),
                    verticalArrangement = Arrangement.spacedBy(16.dp),
                    modifier = Modifier.fillMaxSize()
                ) {
                    items(alertsList) { alert ->
                        AlertCard(alert = alert, onClick = { selectedAlert = alert })
                    }
                }
            }

            // Custom slide-down rotating refresh indicator card
            if (dragAmount > 0f || isLoading) {
                val animatedOffset by animateFloatAsState(targetValue = if (isLoading) 60f else dragAmount / 3)
                Card(
                    shape = RoundedCornerShape(24.dp),
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF1E293B)),
                    elevation = CardDefaults.cardElevation(defaultElevation = 6.dp),
                    modifier = Modifier
                        .align(Alignment.TopCenter)
                        .padding(top = 16.dp)
                        .offset(y = animatedOffset.dp)
                ) {
                    Box(
                        modifier = Modifier.padding(10.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        if (isLoading) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(20.dp),
                                color = Color(0xFF38BDF8),
                                strokeWidth = 2.dp
                            )
                        } else {
                            Icon(
                                imageVector = Icons.Default.ArrowBack,
                                contentDescription = "Pull to refresh",
                                tint = Color(0xFF38BDF8),
                                modifier = Modifier
                                    .size(20.dp)
                                    .rotate(270f + (dragAmount / 400f) * 180f)
                            )
                        }
                    }
                }
            }
        }
    }

    // Detail View Overlay overlaying everything when selected
    selectedAlert?.let { alert ->
        AlertDetailScreen(alert = alert, onBack = { selectedAlert = null })
    }
}

@Composable
fun AlertCard(alert: AlertPayload, onClick: () -> Unit) {
    Card(
        shape = RoundedCornerShape(12.dp),
        colors = CardDefaults.cardColors(containerColor = Color(0xFF1E293B)),
        modifier = Modifier
            .fillMaxWidth()
            .clickable { onClick() }
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(
                horizontalArrangement = Arrangement.SpaceBetween,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    text = alert.alertType.uppercase(),
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Bold,
                    color = Color(0xFF38BDF8)
                )
                
                val scoreColor = when {
                    alert.score >= 4 -> Color(0xFFF43F5E) // Red
                    alert.score == 3 -> Color(0xFFF59E0B) // Yellow
                    else -> Color(0xFF10B981) // Green
                }
                
                Text(
                    text = "Score: ${alert.score}",
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                    color = scoreColor
                )
            }

            Spacer(modifier = Modifier.height(8.dp))

            Text(
                text = alert.description,
                fontSize = 14.sp,
                color = Color(0xFFE2E8F0),
                modifier = Modifier.padding(bottom = 8.dp)
            )

            if (!alert.imageUrl.isNullOrBlank()) {
                AsyncImage(
                    model = alert.imageUrl,
                    contentDescription = "Alert Image",
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(180.dp)
                        .background(Color(0xFF0B1329), RoundedCornerShape(8.dp))
                )
                Spacer(modifier = Modifier.height(8.dp))
            }

            Text(
                text = "Detected at: ${formatTimestamp(alert.createdAt)}",
                fontSize = 12.sp,
                color = Color(0xFF94A3B8)
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AlertDetailScreen(alert: AlertPayload, onBack: () -> Unit) {
    BackHandler {
        onBack()
    }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Session Details", color = Color.White, fontWeight = FontWeight.Bold) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Back", tint = Color.White)
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = Color(0xFF0F172A))
            )
        },
        containerColor = Color(0xFF0B1329) // Rich dark background
    ) { paddingValues ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .padding(24.dp)
        ) {
            Text(
                text = alert.alertType.uppercase(),
                fontSize = 24.sp,
                fontWeight = FontWeight.Bold,
                color = Color(0xFF38BDF8)
            )
            
            Spacer(modifier = Modifier.height(10.dp))
            
            val scoreColor = when {
                alert.score >= 4 -> Color(0xFFF43F5E) // Red
                alert.score == 3 -> Color(0xFFF59E0B) // Yellow
                else -> Color(0xFF10B981) // Green
            }
            
            Card(
                colors = CardDefaults.cardColors(containerColor = scoreColor),
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier.wrapContentSize()
            ) {
                Text(
                    text = "SCORE ${alert.score}",
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Bold,
                    color = Color.White,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                )
            }

            Spacer(modifier = Modifier.height(20.dp))

            Text(
                text = "Description",
                fontSize = 14.sp,
                color = Color(0xFF94A3B8),
                fontWeight = FontWeight.SemiBold
            )
            Text(
                text = alert.description,
                fontSize = 18.sp,
                color = Color.White,
                modifier = Modifier.padding(top = 4.dp, bottom = 20.dp)
            )

            if (!alert.imageUrl.isNullOrBlank()) {
                Text(
                    text = "Threat Capture",
                    fontSize = 14.sp,
                    color = Color(0xFF94A3B8),
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.padding(bottom = 8.dp)
                )
                AsyncImage(
                    model = alert.imageUrl,
                    contentDescription = "Threat Capture Image",
                    contentScale = ContentScale.Fit, // Shows the whole image clearly without cropping
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f)
                        .background(Color(0xFF0F172A), RoundedCornerShape(12.dp))
                )
                Spacer(modifier = Modifier.height(20.dp))
            } else {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f)
                        .background(Color(0xFF1E293B), RoundedCornerShape(12.dp)),
                    contentAlignment = Alignment.Center
                ) {
                    Text("No image captured for this session", color = Color(0xFF64748B), fontSize = 16.sp)
                }
                Spacer(modifier = Modifier.height(20.dp))
            }

            Column(
                verticalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    text = "Camera ID: ${alert.cameraId}",
                    fontSize = 14.sp,
                    color = Color(0xFF94A3B8)
                )
                Text(
                    text = "Detected at: ${formatTimestamp(alert.createdAt)}",
                    fontSize = 14.sp,
                    color = Color(0xFF94A3B8)
                )
            }
        }
    }
}

fun formatTimestamp(isoString: String): String {
    return try {
        val inputFormat = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }
        val cleanStr = isoString.split(".")[0].replace("Z", "")
        val date = inputFormat.parse(cleanStr)
        
        val outputFormat = SimpleDateFormat("d MMMM yyyy , h:mm a", Locale.US).apply {
            timeZone = TimeZone.getDefault()
        }
        outputFormat.format(date)
    } catch (e: Exception) {
        try {
            val parts = isoString.split("T")
            if (parts.size == 2) {
                val date = parts[0]
                val time = parts[1].substring(0, 5)
                "$date $time"
            } else {
                isoString
            }
        } catch (ex: Exception) {
            isoString
        }
    }
}
//mew