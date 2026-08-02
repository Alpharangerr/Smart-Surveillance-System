package com.app.surveillance.Utils.Navigation

import androidx.compose.runtime.Composable
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.navDeepLink
import com.app.surveillance.screens.CameraIdScreen
import com.app.surveillance.screens.SessionScreen

@Composable
fun AppNavGraph(navController: NavHostController) {
    NavHost(
        navController = navController,
        startDestination = "cameraId",
        route = "root_graph"
    ) {
        composable("cameraId") {
            CameraIdScreen(navController)
        }
        composable(
            route = "sessions",
            deepLinks = listOf(
                navDeepLink {
                    uriPattern = "https://dev.surveillance.com/alert"
                },
                navDeepLink {
                    uriPattern = "https://surveillance.com/alert"
                }
            )
        ) {
            SessionScreen(navController)
        }
    }
}
