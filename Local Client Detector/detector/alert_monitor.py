import time
import os
import threading
import json
import cv2
import numpy as np

# Global Firebase initialization state
_firebase_initialized = False

def init_firebase():
    global _firebase_initialized
    if _firebase_initialized:
        return True
    try:
        import firebase_admin
        from firebase_admin import credentials
        
        # Load service account key from project data folder
        key_path = os.path.join(os.path.dirname(__file__), "data", "serviceAccountKey.json")
        if os.path.exists(key_path):
            cred = credentials.Certificate(key_path)
            if not firebase_admin._apps:
                firebase_admin.initialize_app(cred)
            _firebase_initialized = True
            print("[ALERT MONITOR] Firebase Admin SDK initialized successfully.")
            return True
        else:
            print(f"[ALERT MONITOR] Warning: serviceAccountKey.json not found at {key_path}")
    except Exception as e:
        print(f"[ALERT MONITOR] Error initializing Firebase Admin: {e}")
    return False

class AlertMonitor:
    def __init__(self, log_queue, camera_id="128"):
        self.log_queue = log_queue
        self.camera_id = camera_id
        self.last_alert_time = 0.0
        self.alert_cooldown = 10.0  # limit repeated alerts to once every 10 seconds
        self.last_screenshot_path = None

    def process_threat_score(self, threat_score: int, threat_desc: str, active_tracks: list, screenshot_path: str, frame: np.ndarray):
        # Trigger alert if threat score is 4 or 5
        if threat_score > 3:
            now = time.time()
            if now - self.last_alert_time >= self.alert_cooldown:
                self.last_alert_time = now

                # Update or clear the cached screenshot path.
                # IMPORTANT: if screenshot_path is None (e.g. camera covered with no
                # active tracks), we must NOT reuse the previous event's screenshot —
                # that would send a stale/repeated image. Clear the cache instead.
                if screenshot_path:
                    self.last_screenshot_path = screenshot_path
                else:
                    self.last_screenshot_path = None

                # Determine alert type dynamically based on threat description and active tracks
                alert_type = "abnormal_movement"
                desc_lower = threat_desc.lower()
                if "covered" in desc_lower or "tampering" in desc_lower:
                    alert_type = "other"
                elif "hitting" in desc_lower or "striking" in desc_lower or "fight" in desc_lower:
                    alert_type = "abnormal_movement"
                else:
                    found_weapon = False
                    for t in active_tracks:
                        if t.cls in ("knife", "baseball bat", "scissors"):
                            alert_type = "knife"
                            found_weapon = True
                            break
                        elif t.cls == "Gun":
                            alert_type = "gun"
                            found_weapon = True
                            break
                    
                    if not found_weapon:
                        for t in active_tracks:
                            if t.cls == "person":
                                status = getattr(t, "recognition_status", "")
                                if status == "unknown":
                                    alert_type = "suspicious_person"
                                    break
                                elif status == "registered":
                                    alert_type = "face_detected"
                                    break

                # Prepare the image file/bytes
                file_to_send = None
                jpeg_bytes = None

                if self.last_screenshot_path and os.path.exists(self.last_screenshot_path):
                    file_to_send = self.last_screenshot_path
                else:
                    # Fallback: encode the current live frame.
                    try:
                        _, jpeg_buf = cv2.imencode('.jpg', frame)
                        jpeg_bytes = jpeg_buf.tobytes()
                    except Exception as e:
                        print(f"[ALERT MONITOR] Failed to encode frame: {e}")
                        return

                # Send yellow initialization log
                self.log_queue.put(("log", ("ALERT_INITIATED", "SENDING ALERT TO CLOUD...")))

                # Start background thread to prevent UI freezing
                thread = threading.Thread(
                    target=self._send_alert_request,
                    args=(self.camera_id, alert_type, threat_score, threat_desc, file_to_send, jpeg_bytes),
                    daemon=True
                )
                thread.start()

    def _send_alert_request(self, camera_id: str, alert_type: str, score: int, description: str, file_path: str, jpeg_bytes: bytes):
        # 1. Send direct FCM push notification to client device
        try:
            fcm_config_path = os.path.join(os.path.dirname(__file__), "data", "fcm_config.json")
            device_token = None
            if os.path.exists(fcm_config_path):
                with open(fcm_config_path, "r", encoding="utf-8") as f:
                    fcm_data = json.load(f)
                    device_token = fcm_data.get("device_token")
            
            if device_token:
                if init_firebase():
                    from firebase_admin import messaging
                    
                    # Direct deep link URL to open composition app
                    deep_link_url = "https://dev.surveillance.com/alert"
                    
                    message = messaging.Message(
                        notification=messaging.Notification(
                            title=f"⚠️ Threat Alert ({alert_type.upper()})",
                            body=f"Score {score}: {description}"
                        ),
                        data={
                            "score": str(score),
                            "alert_type": alert_type,
                            "description": description,
                            "deep_link": deep_link_url
                        },
                        android=messaging.AndroidConfig(
                            priority="high",
                            notification=messaging.AndroidNotification(
                                sound="default"
                            )
                        ),
                        token=device_token
                    )
                    
                    response = messaging.send(message)
                    self.log_queue.put(("log", ("ALERT_SUCCESS", f"FCM PUSH DIRECT SUCCESS: {response[:15]}...")))
                else:
                    self.log_queue.put(("log", ("ALERT_FAILED", "Firebase not initialized. Check serviceAccountKey.json")))
            else:
                self.log_queue.put(("log", ("ALERT_FAILED", "FCM Device Token missing in fcm_config.json")))
        except Exception as e:
            self.log_queue.put(("log", ("ALERT_FAILED", f"Direct FCM Failed: {str(e)}")))

        # 2. Backup upload to web REST endpoint
        try:
            import requests
            url = "https://cctv-final-backend.onrender.com/api/v1/alerts"
            
            data = {
                'cameraId': str(camera_id),
                'alertType': str(alert_type),
                'score': str(score),
                'description': str(description)
            }
            
            # Perform multi-part form-data file upload
            if file_path and os.path.exists(file_path):
                # Upload the actual file from disk
                with open(file_path, 'rb') as f:
                    files = {
                        'image': (os.path.basename(file_path), f, 'image/jpeg')
                    }
                    response = requests.post(url, data=data, files=files, timeout=30)
            else:
                # Upload the in-memory JPEG bytes
                files = {
                    'image': ('alert.jpg', jpeg_bytes, 'image/jpeg')
                }
                response = requests.post(url, data=data, files=files, timeout=30)

            if response.status_code in (200, 201):
                self.log_queue.put(("log", ("ALERT_SUCCESS", "REST BACKEND ALERT SUCCESSFUL")))
            else:
                err_msg = response.text[:200]
                print(f"[ALERT MONITOR] REST API error response: {response.text}")
                self.log_queue.put(("log", ("ALERT_FAILED", f"REST BACKEND ALERT FAILED: HTTP {response.status_code} - {err_msg}")))
        except Exception as e:
            self.log_queue.put(("log", ("ALERT_FAILED", f"REST BACKEND ALERT FAILED: {str(e)}")))
