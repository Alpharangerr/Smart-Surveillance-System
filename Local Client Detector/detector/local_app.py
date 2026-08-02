import sys
import subprocess
from pathlib import Path

# Auto-redirect to virtual environment if running from a different Python interpreter
def check_and_redirect_venv():
    # The .venv directory is located in the workspace root
    venv_dir = Path(__file__).resolve().parent.parent / ".venv"
    if venv_dir.exists():
        current_prefix = Path(sys.prefix).resolve()
        expected_prefix = venv_dir.resolve()
        
        if current_prefix != expected_prefix:
            if sys.platform.startswith("win"):
                venv_python = venv_dir / "Scripts" / "python.exe"
            else:
                venv_python = venv_dir / "bin" / "python"
                
            if venv_python.exists():
                print(f"[System] Redirecting script execution to virtual environment: {venv_python}")
                try:
                    result = subprocess.run([str(venv_python)] + sys.argv)
                    sys.exit(result.returncode)
                except Exception as e:
                    print(f"[System] Failed to auto-redirect: {e}")

check_and_redirect_venv()

import time
import queue
import threading
import json
import uuid
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from PIL import Image, ImageTk
import cv2
import numpy as np
import copy
import math
import torch

# Add parent directory to path to ensure correct imports
sys.path.append(str(Path(__file__).resolve().parent))
import detect
from alert_monitor import AlertMonitor

class FullScreenVideoPlayer(tk.Toplevel):
    def __init__(self, parent_player, video_path, scores_timeline=None):
        super().__init__()
        self.parent_player = parent_player
        self.video_path = video_path
        self.scores_timeline = scores_timeline or []
        print(f"[DEBUG FullScreenPlayer] scores_timeline={self.scores_timeline}")
        
        self.title("Smart Surveillance - Fullscreen Player")
        self.attributes("-fullscreen", True)
        self.configure(bg="#000000")
        
        # Clone current frame index from parent player cap to start at the exact same playhead!
        self.cap = cv2.VideoCapture(str(video_path))
        if parent_player and parent_player.cap:
            current_frame = parent_player.cap.get(cv2.CAP_PROP_POS_FRAMES)
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, current_frame)
            
        self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.delay_ms = max(5, int(1000 / self.fps))
        
        # Calculate duration of the video
        self.duration_sec = int(self.total_frames / self.fps) or 1
        if not self.scores_timeline:
            self.scores_timeline = [0] * self.duration_sec
            
        self.is_playing = True
        
        # Layout configurations
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        
        # Display Label for scaled frames
        self.display_lbl = tk.Label(self, bg="#000000")
        self.display_lbl.grid(row=0, column=0, sticky="nsew")
        
        # Controls panel at the bottom
        self.controls_panel = tk.Frame(self, bg="#0f172a", height=80)
        self.controls_panel.grid(row=1, column=0, sticky="ew")
        self.controls_panel.grid_propagate(False)
        
        # Play/Pause button
        self.play_btn = tk.Button(
            self.controls_panel,
            text="⏸ Pause",
            font=("Segoe UI", 10, "bold"),
            fg="#f8fafc",
            bg="#334155",
            bd=0,
            padx=12,
            pady=4,
            cursor="hand2",
            command=self.toggle_play
        )
        self.play_btn.pack(side="left", padx=10, pady=20)
        
        # Exit button
        self.exit_btn = tk.Button(
            self.controls_panel,
            text="✕ Exit Fullscreen",
            font=("Segoe UI", 10, "bold"),
            fg="#f8fafc",
            bg="#ef4444",
            bd=0,
            padx=12,
            pady=4,
            cursor="hand2",
            command=self.exit_player
        )
        self.exit_btn.pack(side="right", padx=10, pady=20)
        
        # Clickable, color-coded canvas timeline progress bar
        self.timeline_canvas = tk.Canvas(self.controls_panel, height=24, bg="#1e293b", highlightthickness=0, cursor="hand2")
        self.timeline_canvas.pack(side="left", fill="x", expand=True, padx=10, pady=20)
        
        # Bind events
        self.timeline_canvas.bind("<Configure>", self.draw_timeline)
        self.timeline_canvas.bind("<Button-1>", self.on_timeline_click)
        self.timeline_canvas.bind("<B1-Motion>", self.on_timeline_click)
        
        self.bind("<Escape>", lambda e: self.exit_player())
        self.protocol("WM_DELETE_WINDOW", self.exit_player)
        
        # Start update loop
        self.update_frame()
        
    def draw_timeline(self, event=None):
        self.timeline_canvas.delete("all")
        w = self.timeline_canvas.winfo_width()
        h = self.timeline_canvas.winfo_height()
        if w <= 1:
            return
            
        # Draw color-coded blocks representing threat level at each second of video
        num_secs = len(self.scores_timeline)
        if num_secs == 0:
            num_secs = self.duration_sec
            
        block_w = w / num_secs
        
        threat_colors = {
            0: "#475569", # Slate (Empty)
            1: "#10b981", # Emerald (Safe)
            2: "#eab308", # Yellow (Caution)
            3: "#f97316", # Orange (Warning)
            4: "#ef4444", # Red (High Threat)
            5: "#7f1d1d"  # Dark Red (Critical)
        }
        
        for i in range(num_secs):
            score = self.scores_timeline[i] if i < len(self.scores_timeline) else 0
            color = threat_colors.get(score, "#475569")
            x1 = i * block_w
            x2 = (i + 1) * block_w
            self.timeline_canvas.create_rectangle(x1, 0, x2, h, fill=color, outline="")
            
        # Draw playhead indicator line and circle slider thumb
        current_frame = self.cap.get(cv2.CAP_PROP_POS_FRAMES)
        progress = current_frame / max(1, self.total_frames)
        indicator_x = progress * w
        
        self.timeline_canvas.create_line(indicator_x, 0, indicator_x, h, fill="#ffffff", width=2)
        self.timeline_canvas.create_oval(indicator_x - 5, h/2 - 5, indicator_x + 5, h/2 + 5, fill="#ffffff", outline="#000000")
        
    def on_timeline_click(self, event):
        w = self.timeline_canvas.winfo_width()
        if w <= 1:
            return
        x = max(0, min(event.x, w))
        percentage = x / w
        target_frame = int(percentage * self.total_frames)
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
        self.draw_timeline()
        
    def update_frame(self):
        if not self.winfo_exists():
            return
            
        if self.is_playing and self.cap:
            ret, frame = self.cap.read()
            if not ret:
                # Loop back to start
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = self.cap.read()
                
            if ret:
                # Resize keeping aspect ratio to fill screen
                screen_w = self.winfo_width()
                screen_h = self.winfo_height() - 80 # leave room for controls
                if screen_w > 1 and screen_h > 1:
                    img_h, img_w = frame.shape[:2]
                    aspect_ratio = img_w / img_h
                    
                    new_w = screen_w
                    new_h = int(new_w / aspect_ratio)
                    if new_h > screen_h:
                        new_h = screen_h
                        new_w = int(new_h * aspect_ratio)
                        
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    pil_img = Image.fromarray(frame_rgb)
                    pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                    self.tk_img = ImageTk.PhotoImage(pil_img)
                    self.display_lbl.configure(image=self.tk_img)
                    
                    # Redraw timeline
                    self.draw_timeline()
                    
        self.after(self.delay_ms, self.update_frame)
        
    def toggle_play(self):
        self.is_playing = not self.is_playing
        if self.is_playing:
            self.play_btn.configure(text="⏸ Pause")
        else:
            self.play_btn.configure(text="▶ Play")
            
    def exit_player(self):
        current_frame = self.cap.get(cv2.CAP_PROP_POS_FRAMES)
        if self.parent_player and self.parent_player.winfo_exists():
            self.parent_player.cap.set(cv2.CAP_PROP_POS_FRAMES, current_frame)
            self.parent_player.is_playing = True
            self.parent_player.play_btn.configure(text="⏸ Pause")
            self.parent_player.status_lbl.configure(text="Playing clip...")
            self.parent_player.update_frame()
            
        self.cap.release()
        self.destroy()

class EmbeddedVideoPlayer(tk.Frame):
    def __init__(self, parent, video_path, bg_color, border_color, text_light, text_muted, width=320, height=240, scores_timeline=None):
        super().__init__(parent, bg=bg_color, highlightbackground=border_color, highlightthickness=1)
        self.video_path = video_path
        self.bg_color = bg_color
        self.text_light = text_light
        self.text_muted = text_muted
        self.width = width
        self.height = height
        self.scores_timeline = scores_timeline or []
        print(f"[DEBUG EmbeddedPlayer] scores_timeline={self.scores_timeline}")
        
        self.cap = cv2.VideoCapture(str(video_path))
        self.is_playing = True
        self.after_id = None
        
        # Determine actual video FPS
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 25.0
        if self.fps < 1.0 or self.fps > 120.0:
            self.fps = 25.0
        self.delay_ms = max(5, int(1000 / self.fps))
        
        # Display Label for frames
        self.display_lbl = tk.Label(self, bg="#000000")
        self.display_lbl.pack(padx=5, pady=5, fill="both", expand=True)
        
        # Control bar frame
        self.controls = tk.Frame(self, bg=bg_color)
        self.controls.pack(fill="x", padx=5, pady=(0, 5))
        
        self.play_btn = tk.Button(
            self.controls,
            text="⏸ Pause",
            font=("Segoe UI", 8, "bold"),
            fg=text_light,
            bg="#334155",
            activeforeground=text_light,
            activebackground="#475569",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.toggle_play
        )
        self.play_btn.pack(side="left", padx=2)
        
        self.close_btn = tk.Button(
            self.controls,
            text="✕ Close",
            font=("Segoe UI", 8, "bold"),
            fg=text_light,
            bg="#ef4444",
            activeforeground=text_light,
            activebackground="#dc2626",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.destroy_player
        )
        self.close_btn.pack(side="right", padx=2)
        
        self.status_lbl = tk.Label(
            self.controls,
            text="Playing clip...",
            font=("Segoe UI", 8),
            fg=text_muted,
            bg=bg_color
        )
        self.status_lbl.pack(side="left", padx=5)

        self.fs_btn = tk.Button(
            self.controls,
            text="🖥️ Fullscreen",
            font=("Segoe UI", 8, "bold"),
            fg=text_light,
            bg="#0284c7",
            activeforeground=text_light,
            activebackground="#0369a1",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.open_fullscreen
        )
        self.fs_btn.pack(side="left", padx=5)
        
        # Start playback loop
        self.update_frame()
        
    def update_frame(self):
        if not self.winfo_exists():
            self.cleanup()
            return
            
        if self.is_playing and self.cap:
            ret, frame = self.cap.read()
            if not ret:
                # Video ended, loop back to start
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = self.cap.read()
                
            if ret:
                # Convert BGR (OpenCV) to RGB (PIL)
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(frame)
                pil_img = pil_img.resize((self.width, self.height), Image.Resampling.LANCZOS)
                self.tk_img = ImageTk.PhotoImage(pil_img)
                self.display_lbl.configure(image=self.tk_img)
                
        self.after_id = self.after(self.delay_ms, self.update_frame)
        
    def toggle_play(self):
        self.is_playing = not self.is_playing
        if self.is_playing:
            self.play_btn.configure(text="⏸ Pause")
            self.status_lbl.configure(text="Playing clip...")
        else:
            self.play_btn.configure(text="▶ Play")
            self.status_lbl.configure(text="Paused")
            
    def cleanup(self):
        if self.after_id:
            try:
                self.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None
        if self.cap:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
            
    def destroy_player(self):
        self.cleanup()
        self.destroy()

    def open_fullscreen(self):
        # Pause the embedded player
        self.is_playing = False
        self.play_btn.configure(text="▶ Play")
        self.status_lbl.configure(text="Playing fullscreen...")
        FullScreenVideoPlayer(self, self.video_path, self.scores_timeline)

class RoundedButton(tk.Canvas):
    def __init__(self, parent, text, bg, fg, hover_bg, font, corner_radius=22, height=44, command=None):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.text = text
        self.btn_bg = bg
        self.btn_fg = fg
        self.hover_bg = hover_bg
        self.font = font
        self.corner_radius = corner_radius
        self.command = command
        self.btn_height = height
        
        # Measure text dimensions to determine minimum width
        dummy = self.create_text(0, 0, text=self.text, font=self.font)
        bbox = self.bbox(dummy)
        text_w = bbox[2] - bbox[0]
        self.delete(dummy)
        
        self.btn_width = text_w + 32
        self.configure(width=self.btn_width, height=self.btn_height)
        
        self.rect_id = None
        self.text_id = None
        
        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<Button-1>", self.on_click)
        self.bind("<Configure>", self.on_resize)

    def on_resize(self, event):
        w = event.width
        h = event.height
        if self.rect_id: self.delete(self.rect_id)
        if self.text_id: self.delete(self.text_id)
        self.rect_id = self.draw_rounded_rect(0, 0, w, h, self.corner_radius, fill=self.btn_bg)
        self.text_id = self.create_text(w / 2, h / 2, text=self.text, fill=self.btn_fg, font=self.font)

    def draw_rounded_rect(self, x1, y1, x2, y2, r, **kwargs):
        r = min(r, (x2 - x1) // 2, (y2 - y1) // 2)
        points = [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1
        ]
        return self.create_polygon(points, **kwargs, smooth=True)

    def on_enter(self, event):
        self.itemconfig(self.rect_id, fill=self.hover_bg)

    def on_leave(self, event):
        self.itemconfig(self.rect_id, fill=self.btn_bg)

    def on_click(self, event):
        if self.command:
            self.command()

class LocalSurveillanceApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Smart Surveillance - Local Detector")
        self.root.geometry("1920x1080")
        self.root.configure(bg="#0f172a")  # Slate 900
        self.root.resizable(True, True)

        # Style configurations
        self.style = ttk.Style()
        self.style.theme_use("clam")
        
        # Color palette
        self.bg_color = "#0f172a"      # Slate 900
        self.panel_color = "#1e293b"   # Slate 800
        self.border_color = "#334155"  # Slate 700
        self.text_light = "#f8fafc"    # Slate 50
        self.text_muted = "#94a3b8"    # Slate 400
        self.accent_color = "#10b981"  # Emerald 500
        self.accent_hover = "#059669"  # Emerald 600
        self.danger_color = "#ef4444"  # Rose 500
        self.danger_hover = "#dc2626"  # Rose 600

        # State variables
        self.model = None
        self.capture = None
        self.is_running = False
        self.tracks = {}
        self.identity_memory = {}
        self.frame_index = 0
        self.camera_covered = False
        self._tamper_frames = 0
        self.session_start_time = 0.0
        self.session_scores_timeline = []
        self.fps_window_started = 0
        self.fps_window_frames = 0
        self.display_fps = 0.0
        self.session_id = ""
        self.is_captured_image = False
        self.selected_image_path = None
        self.is_capturing = False
        self.cap = None

        # Multi-pose capture settings
        self.capture_poses = [
            {"key": "front", "label": "Look Front", "desc": "Look directly at the camera"},
            {"key": "left", "label": "Look Left Side", "desc": "Turn your head to the left"},
            {"key": "right", "label": "Look Right Side", "desc": "Turn your head to the right"},
            {"key": "up", "label": "Look Up", "desc": "Tilt your head slightly up"},
            {"key": "down", "label": "Look Down", "desc": "Tilt your head slightly down"}
        ]
        self.current_pose_idx = 0
        self.captured_pose_files = {}
        
        # Queue for thread-safe UI log updates
        self.log_queue = queue.Queue()
        self.alert_monitor = AlertMonitor(self.log_queue, self.load_camera_id())

        # Build UI Container
        self.main_container = tk.Frame(self.root, bg=self.bg_color)
        self.main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

        # Show Loading Page initially
        self.show_loading_page()
        
        # Initialize resources in a separate thread so UI doesn't freeze
        self.root.after(100, self.start_initialization)

    def show_loading_page(self):
        self.clear_container()

        loading_frame = tk.Frame(self.main_container, bg=self.bg_color)
        loading_frame.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        # App title label
        title_label = tk.Label(
            loading_frame,
            text="Smart Surveillance System",
            font=("Segoe UI", 26, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        title_label.pack(pady=(0, 20))

        # Circular spinner canvas
        self.spinner_canvas = tk.Canvas(loading_frame, width=60, height=60, bg=self.bg_color, highlightthickness=0)
        self.spinner_canvas.pack(pady=10)
        
        self.spinner_angle = 0
        self.spinner_arc = self.spinner_canvas.create_arc(
            5, 5, 55, 55,
            start=0, extent=90,
            outline="#38bdf8",  # Sky blue accent
            width=5,
            style=tk.ARC
        )
        
        # Start spinner animation loop
        self.animate_spinner()

        # Hidden status labels to prevent errors on initialization updates
        self.loading_status = tk.Label(loading_frame)
        self.loading_detail = tk.Label(loading_frame)

    def animate_spinner(self):
        if hasattr(self, "spinner_canvas") and self.spinner_canvas.winfo_exists():
            self.spinner_angle = (self.spinner_angle - 12) % 360
            self.spinner_canvas.itemconfig(self.spinner_arc, start=self.spinner_angle)
            self.root.after(30, self.animate_spinner)

    def load_camera_id(self):
        config_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/data/camera_config.json")
        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return str(data.get("camera_id", "128"))
            except Exception:
                pass
        return "128"

    def save_camera_id(self, camera_id):
        config_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/data/camera_config.json")
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump({"camera_id": str(camera_id)}, f, indent=4)
        except Exception as e:
            print(f"Error saving camera ID: {e}")

    def start_initialization(self):
        # We run all initialization (Face recognition and YOLO models) in a background thread
        # to prevent blocking the main GUI thread, keeping the loading animation perfectly smooth.
        threading.Thread(target=self.initialize_resources, daemon=True).start()
        # Start checking the queue for status updates
        self.root.after(100, self.check_init_status)

    def initialize_resources(self):
        try:
            self.log_queue.put(("status", "Initializing Face Recognition system..."))
            try:
                detect.warn_face_recognition_unavailable()
                detect.load_registered_faces()
            except Exception as e:
                print("[WARN] Face recognition warmup failed:", e)

            # Pre-verify model files
            if not detect.POSE_MODEL_PATH.exists():
                self.log_queue.put(("error", f"Pose model weights not found at {detect.POSE_MODEL_PATH}"))
                return
            if not detect.DETECT_MODEL_PATH.exists():
                self.log_queue.put(("error", f"Detection model weights not found at {detect.DETECT_MODEL_PATH}"))
                return
            if not detect.COCO_MODEL_PATH.exists():
                self.log_queue.put(("error", f"COCO model weights not found at {detect.COCO_MODEL_PATH}"))
                return

            self.log_queue.put(("status", "Loading YOLOv8 models..."))
            # Instantiate models
            self.pose_model = detect.YOLO(str(detect.POSE_MODEL_PATH))
            self.detect_model = detect.YOLO(str(detect.DETECT_MODEL_PATH))
            self.coco_model = detect.YOLO(str(detect.COCO_MODEL_PATH))
            
            self.log_queue.put(("status", "Initialization Complete!"))
            self.log_queue.put(("ready", ""))
        except Exception as e:
            self.log_queue.put(("error", f"Startup error: {str(e)}"))

    def check_init_status(self):
        try:
            while True:
                msg_type, val = self.log_queue.get_nowait()
                if msg_type == "status":
                    self.loading_status.configure(text=val)
                elif msg_type == "error":
                    messagebox.showerror("Initialization Error", val)
                    self.root.quit()
                    return
                elif msg_type == "ready":
                    self.show_dashboard_page()
                    return
                self.log_queue.task_done()
        except queue.Empty:
            # Re-schedule check
            self.root.after(100, self.check_init_status)

    def show_dashboard_page(self):
        self.clear_temp_image()
        self.clear_container()
        self.root.geometry("1920x1080")

        # Grid configuration for dashboard
        self.main_container.columnconfigure(0, weight=1)
        
        # Header frame
        header_frame = tk.Frame(self.main_container, bg=self.bg_color)
        header_frame.grid(row=0, column=0, sticky="ew", pady=(30, 10))

        title = tk.Label(
            header_frame,
            text="Smart Surveillance Platform",
            font=("Segoe UI", 26, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        title.pack(anchor="center")

        subtitle = tk.Label(
            header_frame,
            text="Local desktop control and real-time facial recognition intelligence.",
            font=("Segoe UI", 12),
            fg=self.text_muted,
            bg=self.bg_color
        )
        subtitle.pack(anchor="center", pady=(5, 0))

        # Main content frame (centered single card)
        content_frame = tk.Frame(self.main_container, bg=self.bg_color)
        content_frame.grid(row=1, column=0, sticky="nsew")
        self.main_container.rowconfigure(1, weight=1)
        content_frame.columnconfigure(0, weight=1)
        content_frame.rowconfigure(0, weight=1)

        # Centered Control Panel Card
        launch_card = tk.Frame(
            content_frame, 
            bg=self.panel_color, 
            highlightbackground=self.border_color, 
            highlightthickness=1,
            padx=10,
            pady=10
        )
        launch_card.grid(row=0, column=0, padx=20, pady=20)

        launch_title = tk.Label(
            launch_card,
            text="Surveillance Control Panel",
            font=("Segoe UI", 18, "bold"),
            fg=self.text_light,
            bg=self.panel_color
        )
        launch_title.pack(anchor="center", pady=(20, 10))

        launch_desc = tk.Label(
            launch_card,
            text="Launch the local AI surveillance engine, register new face profiles, manage active capture sessions, and review local records and captures.",
            font=("Segoe UI", 11),
            fg=self.text_muted,
            bg=self.panel_color,
            wraplength=420,
            justify="center"
        )
        launch_desc.pack(anchor="center", padx=30, pady=(0, 25))

        # Camera ID Input Option Row (Centered)
        camera_id_frame = tk.Frame(launch_card, bg=self.panel_color)
        camera_id_frame.pack(anchor="center", padx=30, pady=(0, 25))

        camera_id_label = tk.Label(
            camera_id_frame,
            text="Camera ID:",
            font=("Segoe UI", 11, "bold"),
            fg=self.text_light,
            bg=self.panel_color
        )
        camera_id_label.pack(side="left", padx=(0, 10))

        self.camera_id_var = tk.StringVar(value=self.load_camera_id())
        
        camera_id_entry = tk.Entry(
            camera_id_frame,
            textvariable=self.camera_id_var,
            font=("Consolas", 11, "bold"),
            bg="#0b1329",
            fg=self.text_light,
            insertbackground=self.text_light,
            bd=1,
            relief="solid",
            width=10,
            justify="center"
        )
        camera_id_entry.pack(side="left")

        # Status label to show green "Saved!" text
        self.camera_id_status = tk.Label(
            camera_id_frame,
            text="",
            font=("Segoe UI", 10, "bold"),
            fg="#34d399",  # Emerald 400
            bg=self.panel_color
        )

        def save_and_confirm():
            cid = self.camera_id_var.get().strip() or "128"
            self.save_camera_id(cid)
            if hasattr(self, "alert_monitor"):
                self.alert_monitor.camera_id = cid
            self.camera_id_status.configure(text="Saved!")
            self.root.after(2000, lambda: self.camera_id_status.configure(text=""))

        save_id_btn = RoundedButton(
            camera_id_frame,
            text="Save",
            bg=self.accent_color,
            fg=self.text_light,
            hover_bg=self.accent_hover,
            font=("Segoe UI", 10, "bold"),
            height=30,
            corner_radius=15,
            command=save_and_confirm
        )
        save_id_btn.pack(side="left", padx=10)

        # Send Test FCM Notification button beside Save
        test_fcm_btn = RoundedButton(
            camera_id_frame,
            text="🔔 Test FCM",
            bg="#0284c7",  # Sky blue accent
            fg=self.text_light,
            hover_bg="#0369a1",
            font=("Segoe UI", 10, "bold"),
            height=30,
            corner_radius=15,
            command=self.send_test_fcm_notification
        )
        test_fcm_btn.pack(side="left", padx=5)
        self.camera_id_status.pack(side="left", padx=5)

        # Sleek, uniform full-width buttons inside the centered card
        start_btn = RoundedButton(
            launch_card,
            text="Start Detector",
            bg=self.accent_color,
            fg=self.text_light,
            hover_bg=self.accent_hover,
            font=("Segoe UI", 13, "bold"),
            height=44,
            corner_radius=22,
            command=self.start_detector
        )
        start_btn.pack(fill="x", padx=40, pady=(0, 12))

        registry_btn = RoundedButton(
            launch_card,
            text="People Registry",
            bg=self.border_color,
            fg=self.text_light,
            hover_bg="#475569",
            font=("Segoe UI", 13, "bold"),
            height=44,
            corner_radius=22,
            command=self.show_people_registry_page
        )
        registry_btn.pack(fill="x", padx=40, pady=(0, 12))

        sessions_btn = RoundedButton(
            launch_card,
            text="Sessions",
            bg=self.border_color,
            fg=self.text_light,
            hover_bg="#475569",
            font=("Segoe UI", 13, "bold"),
            height=44,
            corner_radius=22,
            command=self.show_sessions_page
        )
        sessions_btn.pack(fill="x", padx=40, pady=(0, 12))

        recordings_btn = RoundedButton(
            launch_card,
            text="Recordings",
            bg=self.border_color,
            fg=self.text_light,
            hover_bg="#475569",
            font=("Segoe UI", 13, "bold"),
            height=44,
            corner_radius=22,
            command=self.show_recordings_page
        )
        recordings_btn.pack(fill="x", padx=40, pady=(0, 12))

        screenshots_btn = RoundedButton(
            launch_card,
            text="Screenshots",
            bg=self.border_color,
            fg=self.text_light,
            hover_bg="#475569",
            font=("Segoe UI", 13, "bold"),
            height=44,
            corner_radius=22,
            command=self.show_screenshots_page
        )
        screenshots_btn.pack(fill="x", padx=40, pady=(0, 12))

        delete_all_btn = RoundedButton(
            launch_card,
            text="🗑️ Delete Everything",
            bg=self.danger_color,
            fg=self.text_light,
            hover_bg=self.danger_hover,
            font=("Segoe UI", 13, "bold"),
            height=44,
            corner_radius=22,
            command=self.confirm_and_delete_everything
        )
        delete_all_btn.pack(fill="x", padx=40, pady=(0, 20))

    def send_test_fcm_notification(self):
        # Prevent freezing the GUI by running in a daemon thread
        threading.Thread(target=self.bg_send_test_fcm, daemon=True).start()

    def bg_send_test_fcm(self):
        try:
            import alert_monitor
            if alert_monitor.init_firebase():
                from firebase_admin import messaging
                
                # Fetch device token from FCM configuration file
                fcm_config_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/data/fcm_config.json")
                device_token = None
                if fcm_config_path.exists():
                    with open(fcm_config_path, "r", encoding="utf-8") as f:
                        fcm_data = json.load(f)
                        device_token = fcm_data.get("device_token")
                
                if device_token:
                    deep_link_url = "https://dev.surveillance.com/alert"
                    message = messaging.Message(
                        notification=messaging.Notification(
                            title="🔴 Smart Surveillance: Live Test",
                            body="This is an on-demand test notification sent directly from your surveillance workstation!"
                        ),
                        data={
                            "score": "1",
                            "alert_type": "test_connection",
                            "description": "FCM Direct Pairing Test Successful",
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
                    # Log message status internally
                    self.log_queue.put(("log", ("ALERT_SUCCESS", "TEST FCM SENT SUCCESSFUL")))
                    # Pop thread-safe message box
                    success_msg = f"Test push notification sent successfully!\nID: {response[:25]}..."
                    self.root.after(0, lambda: messagebox.showinfo("FCM Test Success", success_msg))
                else:
                    self.root.after(0, lambda: messagebox.showerror("FCM Test Error", "FCM Device Token missing in fcm_config.json"))
            else:
                self.root.after(0, lambda: messagebox.showerror("FCM Test Error", "Firebase Admin SDK failed to initialize. Check serviceAccountKey.json"))
        except Exception as e:
            err_msg = str(e)
            self.root.after(0, lambda: messagebox.showerror("FCM Test Error", f"FCM Test failed: {err_msg}"))

    def create_stat_row(self, parent, label_text, val_text, val_color):
        row = tk.Frame(parent, bg=self.panel_color)
        row.pack(fill="x", padx=20, pady=8)

        lbl = tk.Label(row, text=label_text, font=("Segoe UI", 11), fg=self.text_muted, bg=self.panel_color)
        lbl.pack(side="left")

        val = tk.Label(row, text=val_text, font=("Segoe UI", 11, "bold"), fg=val_color, bg=self.panel_color)
        val.pack(side="right")

    def start_detector(self):
        if hasattr(self, "camera_id_var"):
            camera_id = self.camera_id_var.get().strip() or "128"
            self.save_camera_id(camera_id)
            if hasattr(self, "alert_monitor"):
                self.alert_monitor.camera_id = camera_id
                
        self.capture = detect.create_camera_capture()
        if not self.capture.isOpened():
            messagebox.showerror("Camera Error", "Could not open the webcam. Please verify it is connected and not in use by another program.")
            return

        self.is_running = True
        self.tracks = {}
        self.identity_memory = {}
        self.frame_index = 0
        self.fps_window_started = time.time()
        self.fps_window_frames = 0
        self.display_fps = 0.0
        detect.SESSION_ID = str(uuid.uuid4())
        self.session_id = detect.SESSION_ID
        
        # Tamper detection state variables
        self.camera_covered = False
        self._tamper_frames = 0
        
        # Session timeline state variables
        self.session_start_time = time.time()
        self.session_scores_timeline = []

        # Get frame dimensions from camera capture
        ok, first_frame = self.capture.read()
        if ok and first_frame is not None:
            frame_height, frame_width = first_frame.shape[:2]
        else:
            frame_width = detect.CAMERA_WIDTH
            frame_height = detect.CAMERA_HEIGHT

        # Open Session VideoWriter with correct codecs and extensions
        detect.VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        self.session_video_filename = f"session_{self.session_id}.mp4" # fallback
        self.session_video_path = detect.VIDEO_DIR / self.session_video_filename
        self.session_video_writer = None
        
        # Get actual camera frame rate or fall back to CAMERA_TARGET_FPS
        fps = 0.0
        if hasattr(self.capture, "capture"):
            fps = self.capture.capture.get(cv2.CAP_PROP_FPS)
        elif hasattr(self.capture, "get"):
            fps = self.capture.get(cv2.CAP_PROP_FPS)
            
        if fps <= 0 or fps > 60:
            fps = float(detect.CAMERA_TARGET_FPS)

        for codec, extension in detect.VIDEO_WRITER_OPTIONS:
            filename = f"session_{self.session_id}{extension}"
            out_path = detect.VIDEO_DIR / filename
            writer = cv2.VideoWriter(
                str(out_path),
                cv2.VideoWriter_fourcc(*codec),
                fps,
                (frame_width, frame_height)
            )
            if writer.isOpened():
                self.session_video_writer = writer
                self.session_video_filename = filename
                self.session_video_path = out_path
                break
            else:
                writer.release()
                if out_path.exists():
                    try:
                        out_path.unlink()
                    except Exception:
                        pass

        # Proactively write session entry to sessions.json
        sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
        local_sessions = []
        if sessions_path.exists():
            try:
                local_sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
            except Exception:
                local_sessions = []
        
        # Check if session already exists
        session_exists = any(s.get("session_id") == self.session_id for s in local_sessions)
        if not session_exists:
            now = time.time()
            lt = time.localtime(now)
            session_entry = {
                "session_id": self.session_id,
                "started_at": int(now * 1000),
                "date": time.strftime("%m/%d/%Y", lt),
                "time": time.strftime("%I:%M:%S %p", lt),
                "alert_ids": [],
                "video_path": f"data/Local Media/videos/{self.session_video_filename}"
            }
            local_sessions.insert(0, session_entry)
            try:
                sessions_path.write_text(json.dumps(local_sessions, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception as e:
                print(f"Error saving session start locally: {e}")

        # Thread safety lock and background loop structures
        self.tracks_lock = threading.Lock()
        self.latest_frame = None
        self.latest_frame_ts = 0.0
        self.processing_fps = 0.0

        self.show_surveillance_page()
        self.add_log_message("System", f"Surveillance started. Session ID: {self.session_id}")
        self.add_log_message("System", f"Camera resolution: {detect.CAMERA_WIDTH}x{detect.CAMERA_HEIGHT}")
        if self.session_video_writer is not None:
            self.add_log_message("System", f"Recording session to: {self.session_video_filename}")
        else:
            self.add_log_message("System", "Warning: Could not open full session video writer.")

        # Start background detection thread
        self.detection_thread = threading.Thread(target=self.bg_detection_loop, daemon=True)
        self.detection_thread.start()

        # Start the video stream update loop
        self.root.after(10, self.update_camera_frame)

    def bg_detection_loop(self):
        fps_started = time.time()
        fps_frames = 0
        
        last_frame_id = -1
        while self.is_running:
            # Skip duplicate frames from ThreadedCamera
            current_frame_id = getattr(self.capture, "frame_id", 0)
            if current_frame_id == last_frame_id:
                time.sleep(0.002)
                continue
            last_frame_id = current_frame_id

            ok, frame = self.capture.read()
            if not ok:
                time.sleep(0.01)
                continue
                
            frame_ts = time.time()
            self.frame_index += 1
            fps_frames += 1

            # Camera covered/tamper check (standard deviation < 8.0)
            try:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                std_val = float(gray.std())
                if std_val < 8.0:
                    self._tamper_frames += 1
                    if self._tamper_frames >= 20:  # ~0.7 seconds of continuous tampering
                        if not self.camera_covered:
                            self.camera_covered = True
                            print(f"[TAMPER] Camera covered up / tampering detected! (std: {std_val:.2f})")
                            self.log_queue.put(("log", ("Alert", "Camera covered up (suspected tampering)!")))
                else:
                    self._tamper_frames = 0
                    if self.camera_covered:
                        self.camera_covered = False
                        print(f"[TAMPER] Camera coverage cleared. (std: {std_val:.2f})")
                        self.log_queue.put(("log", ("System", "Camera coverage cleared.")))
            except Exception as e:
                print(f"Error checking camera tampering: {e}")

            # Write frame to full session recording
            if hasattr(self, 'session_video_writer') and self.session_video_writer is not None:
                try:
                    self.session_video_writer.write(frame)
                except Exception as e:
                    print(f"Error writing session video frame: {e}")

            # Save latest frame for display thread
            with self.tracks_lock:
                self.latest_frame = frame.copy()
                self.latest_frame_ts = frame_ts

            # Track status changes to log to the GUI
            old_statuses = {tid: t.recognition_status for tid, t in self.tracks.items()}
            
            # Run detect frame (modifies self.tracks and self.identity_memory)
            if self.frame_index == 1 or self.frame_index % detect.DETECTION_STRIDE == 0:
                detect.process_detection_frame(
                    self.pose_model, 
                    self.detect_model, 
                    self.coco_model, 
                    frame, 
                    frame_ts, 
                    self.tracks, 
                    self.identity_memory
                )
                
            # Update media captures
            with self.tracks_lock:
                for track_info in list(self.tracks.values()):
                    detect.update_track_media_capture(track_info, frame, frame_ts)
                    
            # Clear ended tracks
            old_track_ids = set(self.tracks.keys())
            detect.flush_ended_tracks(frame_ts, self.tracks)
            new_track_ids = set(self.tracks.keys())
            ended_tracks = old_track_ids - new_track_ids
            
            # Log state transitions to the GUI via queue
            if ended_tracks:
                for tid in ended_tracks:
                    self.log_queue.put(("log", ("System", f"Track {tid} ended")))
                    
            for tid, track_info in list(self.tracks.items()):
                old_status = old_statuses.get(tid)
                new_status = track_info.recognition_status
                
                # If a track is new
                if old_status is None:
                    display_type = "knife/weapon" if track_info.cls in ("knife", "baseball bat", "scissors") else ("gun" if track_info.cls == "Gun" else track_info.cls)
                    self.log_queue.put(("log", ("System", f"Track {tid} started (Type: {display_type})")))
                
                # If status transitioned
                if old_status != new_status and old_status is not None:
                    if new_status == "registered":
                        self.log_queue.put(("log", ("Registry", f"Track {tid} identified as: {track_info.person_name}")))
                    elif new_status == "partial":
                        self.log_queue.put(("log", ("Alert", f"Track {tid} suspicious: Uncertain face match (suspected {track_info.person_name})!")))
                    elif new_status == "unknown" and track_info.suspicious:
                        self.log_queue.put(("log", ("Alert", f"Track {tid} suspicious: Unknown person detected!")))
                        
            # Sleep slightly to prevent 100% CPU lockup
            time.sleep(0.005)
            
            # Calculate processing FPS
            elapsed = time.time() - fps_started
            if elapsed >= 1.0:
                self.processing_fps = fps_frames / elapsed
                fps_started = time.time()
                fps_frames = 0

    def show_surveillance_page(self):
        self.clear_container()
        self.root.attributes("-fullscreen", True)

        # Grid configuration for Split layout
        self.main_container.columnconfigure(0, weight=3, uniform="surveillance_layout")  # Camera space (left)
        self.main_container.columnconfigure(1, weight=1, uniform="surveillance_layout")  # Log panel space (right)
        self.main_container.rowconfigure(0, weight=1)

        # Left Column: Video feed and control
        left_panel = tk.Frame(self.main_container, bg=self.bg_color)
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left_panel.columnconfigure(0, weight=1)
        left_panel.rowconfigure(0, weight=1)  # Video Label
        left_panel.rowconfigure(1, weight=0)  # Threat Panel
        left_panel.rowconfigure(2, weight=0)  # FPS Indicator

        # Frame surrounding video to give it a nice border
        self.video_frame = tk.Frame(left_panel, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        self.video_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 15))
        self.video_frame.pack_propagate(False)

        # Camera Display Label
        self.camera_label = tk.Label(self.video_frame, bg=self.panel_color)
        self.camera_label.pack(fill=tk.BOTH, expand=True)

        # Threat indicator panel below video feed
        self.threat_panel = tk.Frame(left_panel, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        self.threat_panel.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        
        # Grid inside threat_panel
        self.threat_panel.columnconfigure(0, weight=1)  # Score badge
        self.threat_panel.columnconfigure(1, weight=3)  # Reason text
        self.threat_panel.rowconfigure(0, weight=1)
        
        # Score frame/badge
        self.score_badge = tk.Frame(self.threat_panel, bg="#10b981", padx=15, pady=10) # start with green
        self.score_badge.grid(row=0, column=0, sticky="nsew", padx=15, pady=15)
        
        self.score_val_lbl = tk.Label(
            self.score_badge,
            text="0 / 5",
            font=("Segoe UI", 22, "bold"),
            fg="#f8fafc",
            bg="#10b981"
        )
        self.score_val_lbl.pack(pady=(2, 2))
        
        self.score_text_lbl = tk.Label(
            self.score_badge,
            text="SYSTEM IDLE",
            font=("Segoe UI", 9, "bold"),
            fg="#f8fafc",
            bg="#10b981"
        )
        self.score_text_lbl.pack()

        # Description pane
        desc_frame = tk.Frame(self.threat_panel, bg=self.panel_color)
        desc_frame.grid(row=0, column=1, sticky="nsew", padx=(0, 15), pady=15)
        
        desc_title = tk.Label(
            desc_frame,
            text="Threat Assessment",
            font=("Segoe UI", 11, "bold"),
            fg=self.text_light,
            bg=self.panel_color
        )
        desc_title.pack(anchor="w")
        
        self.threat_desc_lbl = tk.Label(
            desc_frame,
            text="No threat detected. Area is clear.",
            font=("Segoe UI", 10),
            fg=self.text_muted,
            bg=self.panel_color,
            wraplength=480,
            justify="left"
        )
        self.threat_desc_lbl.pack(anchor="w", pady=(4, 0))

        # Diagnostics indicator
        self.fps_label = tk.Label(
            left_panel,
            text="Display FPS: 0.0 | Processing: CPU",
            font=("Segoe UI", 10),
            fg=self.text_muted,
            bg=self.bg_color
        )
        self.fps_label.grid(row=2, column=0, sticky="e", pady=(0, 5))

        # Right Column: Event log sidebar
        right_panel = tk.Frame(self.main_container, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right_panel.columnconfigure(0, weight=1)
        right_panel.rowconfigure(1, weight=1)
        right_panel.rowconfigure(2, weight=0)

        # Log title
        log_header = tk.Label(
            right_panel,
            text="Real-time Activity Logs",
            font=("Segoe UI", 14, "bold"),
            fg=self.text_light,
            bg=self.panel_color
        )
        log_header.grid(row=0, column=0, sticky="w", padx=15, pady=(15, 10))

        # Log Text Box
        self.log_text = tk.Text(
            right_panel,
            bg="#0b1329",  # Rich dark background for console
            fg="#cbd5e1",
            font=("Consolas", 10),
            bd=0,
            padx=10,
            pady=10,
            state=tk.DISABLED,
            wrap=tk.WORD
        )
        self.log_text.grid(row=1, column=0, sticky="nsew", padx=15, pady=(0, 10))

        # Add Scrollbar to Text Box
        scrollbar = ttk.Scrollbar(self.log_text, command=self.log_text.yview)
        scrollbar.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=scrollbar.set)

        # Stop button in right panel below logs
        self.stop_btn = tk.Button(
            right_panel,
            text="Stop Detector",
            font=("Segoe UI", 13, "bold"),
            fg=self.text_light,
            bg=self.danger_color,
            activeforeground=self.text_light,
            activebackground=self.danger_hover,
            bd=0,
            cursor="hand2",
            padx=20,
            pady=10,
            command=self.stop_detector
        )
        self.stop_btn.grid(row=2, column=0, sticky="ew", padx=15, pady=(0, 15))

    def add_log_message(self, category, message):
        if not hasattr(self, "log_text") or not self.log_text.winfo_exists():
            return
        
        timestamp = time.strftime("%H:%M:%S")
        formatted = f"[{timestamp}] [{category}] {message}\n"
        
        self.log_text.configure(state=tk.NORMAL)
        
        # Color coding based on category
        tag_name = category.lower()
        if tag_name not in self.log_text.tag_names():
            if tag_name == "alert":
                self.log_text.tag_config(tag_name, foreground="#f43f5e")  # Rose 500 for alerts
            elif tag_name == "registry":
                self.log_text.tag_config(tag_name, foreground="#34d399")  # Emerald 400 for face matches
            elif tag_name == "system":
                self.log_text.tag_config(tag_name, foreground="#38bdf8")  # Sky 400 for system messages
            elif tag_name == "alert_sent":
                self.log_text.tag_config(tag_name, foreground="#eab308", font=("Consolas", 10, "bold"))  # Yellow & Bold
            elif tag_name == "alert_initiated":
                self.log_text.tag_config(tag_name, foreground="#eab308")  # Yellow
            elif tag_name == "alert_success":
                self.log_text.tag_config(tag_name, foreground="#10b981", font=("Consolas", 10, "bold"))  # Green & Bold
            elif tag_name == "alert_failed":
                self.log_text.tag_config(tag_name, foreground="#f43f5e", font=("Consolas", 10, "bold"))  # Red & Bold
            else:
                self.log_text.tag_config(tag_name, foreground="#94a3b8")
                
        self.log_text.insert(tk.END, formatted, tag_name)
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def calculate_threat_score(self, recent_tracks):
        if getattr(self, "camera_covered", False):
            return 5, "Critical: Camera covered up / tampering detected."

        person_count = 0
        unknown_count = 0
        registered_count = 0
        partial_count = 0
        object_count = 0

        all_people_details = []

        # Weapons list
        active_weapons = []

        people_tracks = []
        for t in recent_tracks:
            if t.cls == "person":
                people_tracks.append(t)
            elif t.cls != "cell phone":
                object_count += 1
                if t.cls in ("knife", "Gun", "grenade", "explosion", "baseball bat", "scissors"):
                    weapon_name = "gun" if t.cls == "Gun" else ("knife/weapon" if t.cls in ("knife", "baseball bat", "scissors") else t.cls)
                    active_weapons.append(weapon_name)

        # 1. Classify individual actions for each person using temporal history
        person_actions = {}  # track_id -> "hitting" (repeated violent action), "gesturing" (simple movements), "calm"
        for t in people_tracks:
            person_count += 1
            if t.recognition_status == "registered":
                registered_count += 1
                dist = getattr(t, "face_distance", 0.0) or 0.0
                pct = detect.distance_to_percent(dist)
                all_people_details.append(f"registered {t.person_name} ({pct}%)")
            elif t.recognition_status == "partial":
                partial_count += 1
                dist = getattr(t, "face_distance", 0.60) or 0.60
                pct = detect.distance_to_percent(dist)
                all_people_details.append(f"suspected {t.person_name} ({pct}%)")
            elif t.recognition_status == "unknown":
                unknown_count += 1
                name = getattr(t, "person_name", None)
                dist = getattr(t, "face_distance", None)
                if name and dist is not None:
                    pct = detect.distance_to_percent(dist)
                    all_people_details.append(f"suspected {name} ({pct}%)")
                else:
                    all_people_details.append("unknown person")

            # Fetch motion history safely
            motion_hist = []
            with self.tracks_lock:
                h = getattr(t, "motion_history", None)
                if h:
                    motion_hist = list(h)

            # Only count hand/arm-specific signals for hitting detection.
            # impulsive/strong are NOT used here — they mix wrist + ankle signals
            # and would fire from leg movement. Only wrist/arm-only signals count.
            swing_count = 0       # wrist direction changes (wrist-only)
            striking_count = 0    # geometric elbow-extension strike (arm-only)
            pytorch_hitting_count = 0  # action model (hitting class, arm-dominated)
            if motion_hist:
                recent_hist = motion_hist[-100:]
                swing_count = sum(1 for labels in recent_hist if "swing" in labels)
                striking_count = sum(1 for labels in recent_hist if "striking" in labels)
                pytorch_hitting_count = sum(1 for labels in recent_hist if "hitting" in labels)

            # Classify as "hitting" only based on hand/arm movements with higher thresholds
            current_action = "calm"
            if pytorch_hitting_count >= 25 and (striking_count >= 2 or swing_count >= 5):
                current_action = "hitting"
            elif striking_count >= 20:
                current_action = "hitting"
            elif swing_count >= 80:
                current_action = "hitting"
            else:
                current_action = "calm"

            # Reset history immediately if a threat is detected so it starts fresh, or if it ended
            prev_action = getattr(t, "last_action", "calm")
            if current_action == "hitting":
                print(f"[THREAT DETECTED] Resetting motion history for Track {t.track_id} to clean slate.")
                with self.tracks_lock:
                    t.motion_history = []
            elif prev_action == "hitting" and current_action != "hitting":
                print(f"[THREAT ENDED] Clearing motion history for Track {t.track_id}.")
                with self.tracks_lock:
                    t.motion_history = []
                current_action = "calm"

            t.last_action = current_action
            person_actions[t.track_id] = current_action

        # 2. Evaluate threat scores based on detected actions
        reasons = []
        max_score = 0

        # Score 4: High Threat (Weapon present OR repeated hitting)
        if max_score < 4:
            score_4_reasons = []
            # Case A: Weapon present
            if active_weapons:
                weapon_names = ", ".join(active_weapons)
                score_4_reasons.append(f"High Threat: Person carrying weapon ({weapon_names}) in secure area.")
            # Case B: Repeated hitting
            hitter_names = [ti.person_name if ti.person_name else f"Person {ti.track_id}"
                            for ti in people_tracks if person_actions.get(ti.track_id) == "hitting"]
            if hitter_names:
                score_4_reasons.append(f"High Threat: Repeated hitting/striking action detected from {', '.join(hitter_names)}.")
            # Case C: Intrusion of 3+ unknown persons
            if (unknown_count + partial_count) >= 3:
                score_4_reasons.append(f"Intrusion Warning: Multiple unknown/suspected persons ({unknown_count + partial_count}) present.")

            if score_4_reasons:
                max_score = 4
                reasons.extend(score_4_reasons)

        # Score 3: Warning (Medium Threat - Group size or registered person with weapon)
        if max_score < 3:
            score_3_reasons = []
            # Case A: Crowd of 3+ people (calm/normal)
            if person_count >= 3:
                score_3_reasons.append(f"Group of {person_count} people detected in the area.")
            # Case B: Registered person with suspected weapon
            if registered_count > 0 and active_weapons:
                weapon_names = ", ".join(active_weapons)
                score_3_reasons.append(f"Warning: Registered person carrying a suspected weapon ({weapon_names}).")

            if score_3_reasons:
                max_score = 3
                reasons.extend(score_3_reasons)

        # Score 2: Caution
        if max_score < 2:
            score_2_reasons = []
            if unknown_count > 0 or partial_count > 0:
                if all_people_details:
                    names_str = ", ".join(all_people_details)
                    if object_count > 0:
                        score_2_reasons.append(f"Caution: Uncertain face match - {names_str} present with object.")
                    else:
                        score_2_reasons.append(f"Caution: Uncertain face match - {names_str} detected.")
                else:
                    if object_count > 0:
                        score_2_reasons.append("Caution: Unrecognized person present with an object.")
                    else:
                        score_2_reasons.append("Caution: Unrecognized person detected.")
            elif object_count > 0:
                score_2_reasons.append("Caution: Tracked object detected in area.")

            if score_2_reasons:
                max_score = 2
                reasons.extend(score_2_reasons)

        # Score 1: Safe
        if max_score == 0 and person_count > 0:
            max_score = 1
            if all_people_details:
                names_str = ", ".join(all_people_details)
                reasons.append(f"Safe: Registered person(s) present ({names_str}). Normal activity.")
            else:
                reasons.append("Safe: Registered person(s) present. Normal activity.")

        # Score 0: Safe
        if person_count == 0 and object_count == 0:
            max_score = 0
            reasons.append("No active targets detected. System idle.")

        # Format final reason text
        reason_text = " AND ".join(reasons)

        # --- Weapon score hold (3 seconds) ---
        WEAPON_HOLD_SEC = 3.0
        now_ts = time.time()
        if not hasattr(self, "_weapon_score_hold"):
            self._weapon_score_hold = {"score": 0, "ts": 0.0, "reason": ""}

        if active_weapons:
            if max_score >= self._weapon_score_hold["score"]:
                self._weapon_score_hold = {"score": max_score, "ts": now_ts, "reason": reason_text}
        else:
            if now_ts - self._weapon_score_hold["ts"] < WEAPON_HOLD_SEC and self._weapon_score_hold["score"] > max_score:
                max_score = self._weapon_score_hold["score"]
                reason_text = self._weapon_score_hold["reason"]

        return max_score, reason_text

    def save_full_feed_threat_screenshot(self, threat_score, active_tracks, frame):
        # Rising-edge trigger: take exactly ONE screenshot when the score first crosses 3+.
        # Reset the trigger only when the score drops back below 3, so each distinct threat
        # event (knife appearance, punch sequence, etc.) produces exactly 1 screenshot.
        if not hasattr(self, "_threat_above_threshold"):
            self._threat_above_threshold = False

        if threat_score < 4:
            # Score dropped — reset so the next threat event can trigger a new screenshot
            self._threat_above_threshold = False
            return

        if self._threat_above_threshold:
            # Score is still elevated but we already took the screenshot for this event
            return

        # First frame this session where score crossed 3+ — take the screenshot
        self._threat_above_threshold = True

        # Pick the first track to associate the screenshot with (prefer weapon tracks, then persons)
        weapon_tracks = [t for t in active_tracks if t.cls != "person"]
        person_tracks = [t for t in active_tracks if t.cls == "person"]
        representative_track = (weapon_tracks or person_tracks or active_tracks or [None])[0]

        now_ts = time.time()
        t = representative_track
        
        if t is not None:
            track_id_val = t.track_id
            cls_val = t.cls
            name_val = t.person_name
            filename = f"threat_{self.session_id}_{track_id_val}_{int(now_ts * 1000)}.jpg"
        else:
            track_id_val = -1
            cls_val = "tamper"
            name_val = None
            filename = f"threat_{self.session_id}_tamper_{int(now_ts * 1000)}.jpg"

        out_path = Path(detect.SESSION_MISC_DIR) / filename
        try:
            cv2.imwrite(str(out_path), frame)
            rel_path = detect.build_public_media_path("Session Misc", filename)

            if t is not None:
                with self.tracks_lock:
                    if t.track_id in self.tracks:
                        self.tracks[t.track_id].screenshot_path = rel_path
                        self.tracks[t.track_id].screenshot_file_path = str(out_path)

            print(f"[THREAT SCREENSHOT] Saved threat screenshot (score={threat_score}, cls={cls_val}): {filename}")

            # Record in session_misc.json
            try:
                misc_file = Path(detect.SESSION_MISC_FILE)
                misc_data = []
                if misc_file.exists():
                    misc_data = json.loads(misc_file.read_text(encoding="utf-8") or "[]")
                
                if not any(item.get("screenshot_path") == rel_path for item in misc_data):
                    misc_data.append({
                        "session_id": self.session_id,
                        "track_id": track_id_val,
                        "screenshot_path": rel_path,
                        "cls": cls_val,
                        "person_name": name_val,
                        "timestamp": int(now_ts * 1000)
                    })
                    misc_file.write_text(json.dumps(misc_data, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception as e:
                print(f"Error saving threat to session_misc.json: {e}")

            alerts_file = Path(detect.LOCAL_ALERTS_FILE)
            if alerts_file.exists():
                try:
                    alerts = json.loads(alerts_file.read_text(encoding="utf-8") or "[]")
                    updated = False
                    for a in alerts:
                        if a.get("session_id") == self.session_id and a.get("track_id") == track_id_val:
                            a["screenshot_path"] = rel_path
                            a["screenshot_file_path"] = str(out_path)
                            updated = True
                    if updated:
                        alerts_file.write_text(json.dumps(alerts, indent=2, ensure_ascii=False), encoding="utf-8")
                except Exception as e:
                    print(f"Error updating alerts.json: {e}")
            return str(out_path)
        except Exception as e:
            print(f"Error saving threat screenshot: {e}")
        return None

    def update_camera_frame(self):
        if not self.is_running or self.capture is None:
            return

        # Process log queue messages
        try:
            while True:
                msg_type, data = self.log_queue.get_nowait()
                if msg_type == "log":
                    category, message = data
                    self.add_log_message(category, message)
                self.log_queue.task_done()
        except queue.Empty:
            pass

        # Retrieve the latest frame and a thread-safe copy of the tracks
        frame = None
        frame_ts = time.time()
        tracks_snapshot = {}
        
        with self.tracks_lock:
            if self.latest_frame is not None:
                frame = self.latest_frame.copy()
                frame_ts = self.latest_frame_ts
            tracks_snapshot = {tid: copy.copy(t) for tid, t in self.tracks.items()}

        if frame is None:
            # If no frame has been processed yet, schedule next update and return
            self.root.after(15, self.update_camera_frame)
            return

        self.fps_window_frames += 1

        # Create overlay frame for display
        display_frame = frame.copy()
        active_motions = set()
        person_count = 0
        object_count = 0
        
        # Build a list of recently-seen tracks for drawing (seen within last 0.20s for smooth visuals)
        recent_tracks = [
            t for t in tracks_snapshot.values()
            if frame_ts - t.last_seen_ts < 0.20
        ]

        # Deduplicate overlapping tracks of the same class using IoU.
        DEDUP_IOU_THRESHOLD = 0.35
        suppressed_ids = set()
        # Sort so the most recently-seen track is prioritised, then by higher confidence
        recent_tracks_sorted = sorted(recent_tracks, key=lambda t: (t.last_seen_ts, t.confidence), reverse=True)
        for i, ti in enumerate(recent_tracks_sorted):
            if ti.track_id in suppressed_ids:
                continue
            for tj in recent_tracks_sorted[i + 1:]:
                if tj.track_id in suppressed_ids:
                    continue
                is_same_category = False
                if ti.cls == tj.cls:
                    is_same_category = True
                else:
                    weapons = {"knife", "baseball bat", "scissors", "Gun", "grenade"}
                    if ti.cls in weapons and tj.cls in weapons:
                        is_same_category = True
                        
                if not is_same_category:
                    continue
                # Use body_bbox for persons (larger, more stable) for IoU.
                # Also deduplicate using intersection ratio for weapons to avoid multiple overlapping boxes on a single object.
                bbox_i = ti.body_bbox if ti.body_bbox is not None else ti.bbox
                bbox_j = tj.body_bbox if tj.body_bbox is not None else tj.bbox
                iou = detect.get_box_iou(bbox_i, bbox_j)
                area_i = (bbox_i[2] - bbox_i[0]) * (bbox_i[3] - bbox_i[1])
                area_j = (bbox_j[2] - bbox_j[0]) * (bbox_j[3] - bbox_j[1])
                smaller_box = bbox_i if area_i < area_j else bbox_j
                larger_box = bbox_j if area_i < area_j else bbox_i
                ratio_smaller = detect.get_box_intersection_ratio(smaller_box, larger_box)
                if iou >= DEDUP_IOU_THRESHOLD or ratio_smaller >= 0.45:
                    suppressed_ids.add(tj.track_id)

        for track_info in recent_tracks_sorted:
            if track_info.track_id in suppressed_ids:
                continue
            detect.draw_detection_box(display_frame, track_info)
            if track_info.motion_labels:
                active_motions.update(track_info.motion_labels)
            if track_info.cls == "person":
                person_count += 1
            else:
                object_count += 1

        # Separate filter for Threat Assessment (seen within last 0.60s to prevent flickering scores)
        threat_tracks = [
            t for t in tracks_snapshot.values()
            if frame_ts - t.last_seen_ts < 0.60
        ]
        threat_tracks_sorted = sorted(threat_tracks, key=lambda t: (t.last_seen_ts, t.confidence), reverse=True)
        threat_suppressed_ids = set()
        for i, ti in enumerate(threat_tracks_sorted):
            if ti.track_id in threat_suppressed_ids:
                continue
            for tj in threat_tracks_sorted[i + 1:]:
                if tj.track_id in threat_suppressed_ids:
                    continue
                is_same_category = False
                if ti.cls == tj.cls:
                    is_same_category = True
                else:
                    weapons = {"knife", "baseball bat", "scissors", "Gun", "grenade"}
                    if ti.cls in weapons and tj.cls in weapons:
                        is_same_category = True
                        
                if not is_same_category:
                    continue
                bbox_i = ti.body_bbox if ti.body_bbox is not None else ti.bbox
                bbox_j = tj.body_bbox if tj.body_bbox is not None else tj.bbox
                iou = detect.get_box_iou(bbox_i, bbox_j)
                area_i = (bbox_i[2] - bbox_i[0]) * (bbox_i[3] - bbox_i[1])
                area_j = (bbox_j[2] - bbox_j[0]) * (bbox_j[3] - bbox_j[1])
                smaller_box = bbox_i if area_i < area_j else bbox_j
                larger_box = bbox_j if area_i < area_j else bbox_i
                ratio_smaller = detect.get_box_intersection_ratio(smaller_box, larger_box)
                if iou >= DEDUP_IOU_THRESHOLD or ratio_smaller >= 0.45:
                    threat_suppressed_ids.add(tj.track_id)

        active_unsuppressed_threat_tracks = [t for t in threat_tracks_sorted if t.track_id not in threat_suppressed_ids]
        threat_score, threat_desc = self.calculate_threat_score(active_unsuppressed_threat_tracks)
        
        # Save full-feed screenshot if threat is 3 or above
        screenshot_path = self.save_full_feed_threat_screenshot(threat_score, active_unsuppressed_threat_tracks, frame)
        
        # Monitor threat score for yellow bold ALERT SENT log
        if hasattr(self, "alert_monitor"):
            self.alert_monitor.process_threat_score(threat_score, threat_desc, active_unsuppressed_threat_tracks, screenshot_path, frame)
        
        # Record session threat scores timeline per second
        if hasattr(self, 'session_start_time') and self.session_start_time > 0:
            elapsed_sec = int(time.time() - self.session_start_time)
            if not hasattr(self, 'session_scores_timeline') or self.session_scores_timeline is None:
                self.session_scores_timeline = []
            
            # Fill gaps up to elapsed_sec with the current threat score
            current_len = len(self.session_scores_timeline)
            if elapsed_sec >= current_len:
                for sec in range(current_len, elapsed_sec + 1):
                    self.session_scores_timeline.append(threat_score)
        
        # Update threat UI panels
        threat_colors = {
            0: ("#475569", "EMPTY"),
            1: ("#10b981", "SAFE / IDLE"),
            2: ("#eab308", "CAUTION"),
            3: ("#f97316", "WARNING"),
            4: ("#ef4444", "HIGH THREAT"),
            5: ("#7f1d1d", "CRITICAL THREAT")
        }
        badge_bg, badge_txt = threat_colors.get(threat_score, ("#475569", "UNKNOWN"))
        self.score_badge.configure(bg=badge_bg)
        self.score_val_lbl.configure(text=f"{threat_score} / 5", bg=badge_bg)
        self.score_text_lbl.configure(text=badge_txt, bg=badge_bg)
        self.threat_desc_lbl.configure(text=threat_desc)

        # Calculate Frame Rate (GUI update rate vs background Processing rate)
        elapsed = time.time() - self.fps_window_started
        if elapsed >= 1.0:
            self.display_fps = self.fps_window_frames / elapsed
            self.fps_window_started = time.time()
            self.fps_window_frames = 0
            
            # Format accelerator name premium
            if isinstance(detect.TRACK_DEVICE, int) or (isinstance(detect.TRACK_DEVICE, str) and detect.TRACK_DEVICE.isdigit()) or "cuda" in str(detect.TRACK_DEVICE).lower():
                device_str = f"GPU ({torch.cuda.get_device_name(0)})" if torch.cuda.is_available() else "GPU"
            else:
                device_str = "CPU"
            self.fps_label.configure(text=f"Display FPS: {self.display_fps:.1f} (Proc: {self.processing_fps:.1f} FPS) | Processing: {device_str}")

        # Render combined frame (frame + side panel overlay)
        window_view = detect.create_sidebar_view(display_frame, self.display_fps, person_count, object_count, active_motions)

        # Render window_view to Tkinter Label
        # BGR (OpenCV) to RGB
        rgb_frame = cv2.cvtColor(window_view, cv2.COLOR_BGR2RGB)
        
        # Scale to fit label size while preserving aspect ratio
        height, width = rgb_frame.shape[:2]
        label_width = self.video_frame.winfo_width()
        label_height = self.video_frame.winfo_height()
        
        if label_width > 100 and label_height > 100:
            scale_w = label_width / width
            scale_h = label_height / height
            scale = min(scale_w, scale_h)
            new_w = int(width * scale)
            new_h = int(height * scale)
            rgb_frame = cv2.resize(rgb_frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        # Convert to PIL Image -> ImageTk
        pil_image = Image.fromarray(rgb_frame)
        self.img_tk = ImageTk.PhotoImage(image=pil_image)
        self.camera_label.configure(image=self.img_tk)

        # Schedule next update
        if self.is_running:
            self.root.after(15, self.update_camera_frame)

    def stop_detector(self):
        self.is_running = False
        # Safely join background detection thread
        if hasattr(self, "detection_thread") and self.detection_thread.is_alive():
            self.detection_thread.join(timeout=1.0)
            
        if self.capture is not None:
            self.capture.release()
            self.capture = None
            
        # Clean up session video writer
        if hasattr(self, 'session_video_writer') and self.session_video_writer is not None:
            try:
                self.session_video_writer.release()
            except Exception:
                pass
            self.session_video_writer = None
        
        # Clean up any active video writers or temporary assets
        for track_info in self.tracks.values():
            detect.reset_suspicious_media(track_info)
        
        self.tracks = {}
        self.identity_memory = {}
        
        # Clean up any active video player widget
        if hasattr(self, 'active_video_player') and self.active_video_player:
            try:
                self.active_video_player.destroy_player()
            except Exception:
                pass
            self.active_video_player = None
            
        # Update the session entry in sessions.json with the scores timeline and duration!
        if hasattr(self, "session_id") and hasattr(self, "session_scores_timeline") and self.session_scores_timeline:
            try:
                sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
                if sessions_path.exists():
                    sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
                    for s in sessions:
                        if s.get("session_id") == self.session_id:
                            s["scores_timeline"] = self.session_scores_timeline
                            s["duration_sec"] = len(self.session_scores_timeline)
                            break
                    sessions_path.write_text(json.dumps(sessions, indent=2, ensure_ascii=False), encoding="utf-8")
                    print(f"[SESSION] Saved timeline of {len(self.session_scores_timeline)} seconds for session {self.session_id}")
            except Exception as e:
                print(f"Error saving session timeline on stop: {e}")
            
        self.root.attributes("-fullscreen", False)
        self.show_dashboard_page()

    def confirm_and_delete_everything(self):
        confirm = messagebox.askyesno(
            "Wipe All Data", 
            "Are you absolutely sure you want to delete everything?\n\nThis will permanently delete:\n- All session records and video files\n- All threat alerts and screenshot files\n- All registered face profiles and photos\n- Reset Camera ID settings\n- Remove all debug logs\n\nThis action CANNOT be undone!"
        )
        if not confirm:
            return
            
        try:
            # 1. Reset sessions.json
            sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
            sessions_path.write_text("[]", encoding="utf-8")
            
            # 2. Reset alerts.json
            alerts_path = Path(detect.LOCAL_ALERTS_FILE)
            alerts_path.write_text("[]", encoding="utf-8")
            
            # 3. Reset registered_faces.json
            registered_faces_path = Path(detect.REGISTERED_FACES_FILE)
            registered_faces_path.write_text("[]", encoding="utf-8")
            
            # 4. Clean registered_faces directory
            faces_dir = Path(detect.REGISTERED_FACES_DIR)
            if faces_dir.exists():
                for f in faces_dir.glob("*"):
                    if f.is_file():
                        f.unlink()
            else:
                faces_dir.mkdir(parents=True, exist_ok=True)
                
            # 5. Clean videos directory
            videos_dir = Path(detect.VIDEO_DIR)
            if videos_dir.exists():
                for f in videos_dir.glob("*"):
                    if f.is_file():
                        f.unlink()
            else:
                videos_dir.mkdir(parents=True, exist_ok=True)
                
            # 6. Clean snapshots directory
            snapshots_dir = Path(detect.SNAPSHOT_DIR)
            if snapshots_dir.exists():
                for f in snapshots_dir.glob("*"):
                    if f.is_file():
                        f.unlink()
            else:
                snapshots_dir.mkdir(parents=True, exist_ok=True)

            # 7. Reset camera_config.json
            camera_config_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/data/camera_config.json")
            if camera_config_path.exists():
                try:
                    camera_config_path.unlink()
                except Exception:
                    pass
            self.camera_id_var.set("128")
            if hasattr(self, "alert_monitor"):
                self.alert_monitor.camera_id = "128"

            # 8. Delete mask_debug.log
            debug_log_path = Path("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector/data/mask_debug.log")
            if debug_log_path.exists():
                try:
                    debug_log_path.unlink()
                except Exception:
                    pass
                
            # 9. Reset session_misc.json and clean Session Misc folder
            misc_file = Path(detect.SESSION_MISC_FILE)
            misc_file.write_text("[]", encoding="utf-8")
            misc_dir = Path(detect.SESSION_MISC_DIR)
            if misc_dir.exists():
                for f in misc_dir.glob("*"):
                    if f.is_file():
                        try:
                            f.unlink()
                        except Exception:
                            pass
            else:
                misc_dir.mkdir(parents=True, exist_ok=True)

            messagebox.showinfo("Success", "All app data, sessions, alerts, videos, logs, and face profiles have been deleted successfully!")
            
            # Refresh the dashboard
            self.show_dashboard_page()
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred while wiping data: {e}")

    def clear_temp_image(self):
        self.is_capturing = False
        if hasattr(self, "cap") and self.cap is not None:
            self.cap.release()
            self.cap = None

        # Clean up any multi-pose temporary captures
        if hasattr(self, "captured_pose_files") and self.captured_pose_files:
            for p in self.captured_pose_files.values():
                try:
                    Path(p).unlink()
                except Exception:
                    pass
            self.captured_pose_files = {}

        if hasattr(self, "is_captured_image") and self.is_captured_image and hasattr(self, "selected_image_path") and self.selected_image_path:
            p = Path(self.selected_image_path)
            if p.exists():
                try:
                    p.unlink()
                except Exception as e:
                    print(f"Error cleaning up temp image: {e}")
        self.is_captured_image = False
        self.selected_image_path = None

    def show_people_registry_page(self):
        self.clear_temp_image()
        self.clear_container()
        self.root.geometry("1920x1080")

        # Split layout configuration
        self.main_container.columnconfigure(0, weight=1, uniform="registry_layout")
        self.main_container.columnconfigure(1, weight=1, uniform="registry_layout")
        self.main_container.rowconfigure(0, weight=1)

        # Left Pane: Register Form
        left_pane = tk.Frame(self.main_container, bg=self.bg_color)
        left_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 15))
        
        title_lbl = tk.Label(
            left_pane,
            text="People Registry",
            font=("Segoe UI", 24, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        title_lbl.pack(anchor="w", pady=(0, 20))

        # Card container
        register_card = tk.Frame(left_pane, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        register_card.pack(fill="both", expand=True)

        card_title = tk.Label(
            register_card,
            text="Register New Person",
            font=("Segoe UI", 16, "bold"),
            fg=self.text_light,
            bg=self.panel_color
        )
        card_title.pack(anchor="w", padx=20, pady=(20, 15))

        # Name Input
        name_lbl = tk.Label(
            register_card,
            text="Person's Name",
            font=("Segoe UI", 11, "bold"),
            fg=self.text_muted,
            bg=self.panel_color
        )
        name_lbl.pack(anchor="w", padx=20, pady=(5, 5))

        self.name_entry = tk.Entry(
            register_card,
            font=("Segoe UI", 12),
            bg="#0f172a",
            fg=self.text_light,
            insertbackground=self.text_light,
            bd=1,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=self.border_color,
            highlightcolor=self.accent_color
        )
        self.name_entry.pack(fill="x", padx=20, pady=(0, 15))

        # Image source buttons frame
        img_btns_frame = tk.Frame(register_card, bg=self.panel_color)
        img_btns_frame.pack(fill="x", padx=20, pady=(0, 10))

        self.browse_btn = tk.Button(
            img_btns_frame,
            text="Browse Image File",
            font=("Segoe UI", 11, "bold"),
            fg=self.text_light,
            bg=self.border_color,
            activeforeground=self.text_light,
            activebackground="#475569",
            bd=0,
            cursor="hand2",
            padx=15,
            pady=8,
            command=self.browse_image_file
        )
        self.browse_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.capture_btn = tk.Button(
            img_btns_frame,
            text="Capture Face",
            font=("Segoe UI", 11, "bold"),
            fg=self.text_light,
            bg=self.border_color,
            activeforeground=self.text_light,
            activebackground="#475569",
            bd=0,
            cursor="hand2",
            padx=15,
            pady=8,
            command=self.start_live_capture
        )
        self.capture_btn.pack(side="left", fill="x", expand=True, padx=(8, 0))

        # Buttons for capture mode (hidden initially)
        self.snap_btn = tk.Button(
            img_btns_frame,
            text="Snap Photo",
            font=("Segoe UI", 11, "bold"),
            fg=self.text_light,
            bg=self.accent_color,
            activeforeground=self.text_light,
            activebackground=self.accent_hover,
            bd=0,
            cursor="hand2",
            padx=15,
            pady=8,
            command=self.snap_photo
        )

        self.cancel_capture_btn = tk.Button(
            img_btns_frame,
            text="Cancel Capture",
            font=("Segoe UI", 11, "bold"),
            fg=self.text_light,
            bg=self.danger_color,
            activeforeground=self.text_light,
            activebackground=self.danger_hover,
            bd=0,
            cursor="hand2",
            padx=15,
            pady=8,
            command=self.cancel_capture
        )

        # Path display
        self.img_path_lbl = tk.Label(
            register_card,
            text="No image selected",
            font=("Segoe UI", 9, "italic"),
            fg=self.text_muted,
            bg=self.panel_color,
            anchor="w"
        )
        self.img_path_lbl.pack(fill="x", padx=20, pady=(0, 10))

        # Preview frame wrapper to enforce fixed 320x240 pixels size
        preview_frame = tk.Frame(
            register_card,
            bg="#0f172a",
            width=320,
            height=240,
            highlightthickness=1,
            highlightbackground=self.border_color
        )
        preview_frame.pack(padx=20, pady=(0, 15))
        preview_frame.pack_propagate(False)

        self.preview_lbl = tk.Label(
            preview_frame,
            text="Image Preview",
            font=("Segoe UI", 11),
            fg=self.text_muted,
            bg="#0f172a"
        )
        self.preview_lbl.pack(fill="both", expand=True)

        # Status Label
        self.register_status_lbl = tk.Label(
            register_card,
            text="",
            font=("Segoe UI", 10),
            fg=self.accent_color,
            bg=self.panel_color
        )
        self.register_status_lbl.pack(pady=(0, 5))

        # Bottom buttons frame
        action_btns_frame = tk.Frame(register_card, bg=self.panel_color)
        action_btns_frame.pack(fill="x", side="bottom", padx=20, pady=20)

        self.register_btn = tk.Button(
            action_btns_frame,
            text="Register Profile",
            font=("Segoe UI", 12, "bold"),
            fg=self.text_light,
            bg=self.accent_color,
            activeforeground=self.text_light,
            activebackground=self.accent_hover,
            bd=0,
            cursor="hand2",
            padx=20,
            pady=10,
            command=self.submit_registration
        )
        self.register_btn.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.back_btn = tk.Button(
            action_btns_frame,
            text="Back to Dashboard",
            font=("Segoe UI", 12, "bold"),
            fg=self.text_light,
            bg="#475569",
            activeforeground=self.text_light,
            activebackground="#334155",
            bd=0,
            cursor="hand2",
            padx=20,
            pady=10,
            command=self.show_dashboard_page
        )
        self.back_btn.pack(side="left", fill="x", expand=True, padx=(10, 0))

        # Right Pane: Profiles list
        right_pane = tk.Frame(self.main_container, bg=self.bg_color)
        right_pane.grid(row=0, column=1, sticky="nsew", padx=(15, 0))

        list_title = tk.Label(
            right_pane,
            text="Registered Profiles",
            font=("Segoe UI", 24, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        list_title.pack(anchor="w", pady=(0, 20))

        list_card = tk.Frame(right_pane, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        list_card.pack(fill="both", expand=True)

        # Setup scrollable frame
        canvas = tk.Canvas(list_card, bg=self.panel_color, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_card, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=self.panel_color)
        
        def _configure_canvas(event):
            canvas.itemconfig(canvas_window, width=event.width)
        canvas.bind("<Configure>", _configure_canvas)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side="right", fill="y", pady=10)

        # Enable mouse scroll when hover
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        # Populate profiles
        self.thumbnails_references = []
        
        faces_json_path = Path(detect.REGISTERED_FACES_FILE)
        profiles = []
        if faces_json_path.exists():
            try:
                profiles = json.loads(faces_json_path.read_text(encoding="utf-8") or "[]")
            except Exception as e:
                print(f"Error reading registered faces: {e}")
        
        if not profiles:
            empty_lbl = tk.Label(
                scrollable_frame,
                text="No registered face profiles found.",
                font=("Segoe UI", 11, "italic"),
                fg=self.text_muted,
                bg=self.panel_color
            )
            empty_lbl.pack(pady=40, fill="x")
        else:
            for idx, profile in enumerate(profiles):
                row_frame = tk.Frame(scrollable_frame, bg=self.panel_color)
                row_frame.pack(fill="x", pady=5)

                # Thumbnail image
                file_name = profile.get("file_name")
                if not file_name and "file_names" in profile and profile["file_names"]:
                    file_name = profile["file_names"][0] # Use front view as thumbnail
                img_lbl = None
                if file_name:
                    img_path = Path(detect.REGISTERED_FACES_DIR) / file_name
                    if img_path.exists():
                        try:
                            pil_img = Image.open(img_path)
                            pil_img = pil_img.resize((50, 50), Image.Resampling.LANCZOS)
                            tk_img = ImageTk.PhotoImage(pil_img)
                            self.thumbnails_references.append(tk_img)
                            img_lbl = tk.Label(row_frame, image=tk_img, bg=self.panel_color)
                        except Exception as e:
                            print(f"Error rendering thumbnail: {e}")
                
                if not img_lbl:
                    img_lbl = tk.Label(
                        row_frame,
                        text="[No Image]",
                        font=("Segoe UI", 9, "italic"),
                        fg=self.text_muted,
                        bg=self.panel_color,
                        width=6,
                        height=3
                    )
                img_lbl.pack(side="left", padx=10, pady=5)

                # Info label (Name + Date)
                info_frame = tk.Frame(row_frame, bg=self.panel_color)
                info_frame.pack(side="left", fill="y", padx=5)

                name_lbl = tk.Label(
                    info_frame,
                    text=profile.get("name"),
                    font=("Segoe UI", 12, "bold"),
                    fg=self.text_light,
                    bg=self.panel_color,
                    anchor="w"
                )
                name_lbl.pack(anchor="w", pady=(2, 0))

                created_at = profile.get("created_at")
                date_str = ""
                if created_at:
                    try:
                        date_str = f"Registered: {time.strftime('%Y-%m-%d %H:%M', time.localtime(created_at/1000.0))}"
                    except Exception:
                        pass
                
                date_lbl = tk.Label(
                    info_frame,
                    text=date_str,
                    font=("Segoe UI", 9),
                    fg=self.text_muted,
                    bg=self.panel_color,
                    anchor="w"
                )
                date_lbl.pack(anchor="w")

                # Delete Button
                del_btn = tk.Button(
                    row_frame,
                    text="Delete",
                    font=("Segoe UI", 10, "bold"),
                    fg=self.text_light,
                    bg=self.danger_color,
                    activeforeground=self.text_light,
                    activebackground=self.danger_hover,
                    bd=0,
                    cursor="hand2",
                    padx=12,
                    pady=6,
                    command=lambda p=profile: self.delete_profile(p)
                )
                del_btn.pack(side="right", padx=15, pady=10)

                # Separator line
                if idx < len(profiles) - 1:
                    sep = tk.Frame(scrollable_frame, bg=self.border_color, height=1)
                    sep.pack(fill="x", padx=10, pady=5)

    def browse_image_file(self):
        self.clear_temp_image()
        file_path = filedialog.askopenfilename(
            title="Select Face Image",
            filetypes=[("Image files", "*.jpg *.jpeg *.png")]
        )
        if file_path:
            self.selected_image_path = file_path
            self.is_captured_image = False
            self.update_preview_image(file_path)

    def start_live_capture(self, retaking_pose_key=None):
        self.clear_temp_image()

        # Check if we are retaking a specific pose
        self.retaking_pose_key = retaking_pose_key
        is_retake = retaking_pose_key is not None

        # Reset capture state only if starting a fresh registration
        if not is_retake:
            self.current_pose_idx = 0
            self.captured_pose_files = {}

        # Set up a loading animation screen in the camera window
        self.camera_loaded = False
        self.camera_loading_ticks = 0
        self.preview_lbl.configure(image="", text="🎥 Loading Camera Feed...", font=("Segoe UI", 12, "bold"), fg=self.accent_color)
        self.root.update()

        self.cap = cv2.VideoCapture(detect.WEBCAM_INDEX)
        if not self.cap.isOpened():
            messagebox.showerror("Camera Error", "Could not open the webcam. Please verify it is connected and not in use by another program.")
            return

        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        self.is_capturing = True

        # Swap buttons inside form
        self.browse_btn.pack_forget()
        self.capture_btn.pack_forget()

        self.snap_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.cancel_capture_btn.pack(side="left", fill="x", expand=True, padx=(8, 0))

        self.img_path_lbl.configure(text="Capturing live feed...")
        
        # Set pose instruction
        if is_retake:
            target_pose = next((p for p in self.capture_poses if p["key"] == retaking_pose_key), self.capture_poses[0])
            self.register_status_lbl.configure(
                text=f"RETAKING: {target_pose['label']} — {target_pose['desc']}", 
                fg="#f59e0b" # Amber color for warning/editing
            )
        else:
            pose = self.capture_poses[self.current_pose_idx]
            self.register_status_lbl.configure(
                text=f"Pose {self.current_pose_idx + 1} of 5: {pose['label']} — {pose['desc']}", 
                fg=self.accent_color
            )

        self.update_live_capture()

    def update_live_capture(self):
        if not self.is_capturing or self.cap is None:
            return

        ret, frame = self.cap.read()
        if ret:
            self.camera_loaded = True
            self.last_captured_frame = frame.copy()

            flipped = cv2.flip(frame, 1)
            h, w = flipped.shape[:2]
            cx, cy = w // 2, h // 2
            rw, rh = 220, 220
            
            # Show visual guide box
            color = (16, 185, 129)  # Emerald 500
            cv2.rectangle(flipped, (cx - rw//2, cy - rh//2), (cx + rw//2, cy + rh//2), color, 2)

            rgb = cv2.cvtColor(flipped, cv2.COLOR_BGR2RGB)
            rgb_resized = cv2.resize(rgb, (320, 240), interpolation=cv2.INTER_LINEAR)
            pil_img = Image.fromarray(rgb_resized)
            tk_img = ImageTk.PhotoImage(pil_img)
            self.preview_lbl.configure(image=tk_img, text="")
            self.preview_lbl.image = tk_img
        else:
            if not self.camera_loaded:
                # Cycle loading ticks for animated ellipsis
                self.camera_loading_ticks += 1
                dots = "." * (1 + (self.camera_loading_ticks // 5) % 3)
                self.preview_lbl.configure(text=f"🎥 Loading Camera Feed{dots}")

        self.root.after(30, self.update_live_capture)

    def snap_photo(self):
        if not self.is_capturing or self.cap is None or not hasattr(self, "last_captured_frame") or self.last_captured_frame is None:
            messagebox.showerror("Error", "No camera frame available to snap.")
            return

        # Check if we are in retake mode
        is_retake = hasattr(self, "retaking_pose_key") and self.retaking_pose_key is not None

        if is_retake:
            pose_key = self.retaking_pose_key
            temp_filename = f"temp_captured_{pose_key}_{uuid.uuid4().hex[:8]}.jpg"
            temp_path = Path(detect.REGISTERED_FACES_DIR) / temp_filename
            
            cv2.imwrite(str(temp_path), self.last_captured_frame)
            
            # Clean up old file
            old_path = self.captured_pose_files.get(pose_key)
            if old_path and Path(old_path).exists():
                try:
                    Path(old_path).unlink()
                except Exception:
                    pass
                    
            self.captured_pose_files[pose_key] = str(temp_path)
            self.retaking_pose_key = None

            # Stop camera stream
            self.is_capturing = False
            self.cap.release()
            self.cap = None

            # Restore form buttons
            self.snap_btn.pack_forget()
            self.cancel_capture_btn.pack_forget()

            self.browse_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))
            self.capture_btn.pack(side="left", fill="x", expand=True, padx=(8, 0))

            # Redraw review grid
            self.show_review_wizard()
            self.register_status_lbl.configure(text="Pose updated successfully! You can register or edit other poses.", fg=self.accent_color)
        else:
            # Save this pose image
            pose = self.capture_poses[self.current_pose_idx]
            temp_filename = f"temp_captured_{pose['key']}_{uuid.uuid4().hex[:8]}.jpg"
            
            Path(detect.REGISTERED_FACES_DIR).mkdir(parents=True, exist_ok=True)
            temp_path = Path(detect.REGISTERED_FACES_DIR) / temp_filename
            
            cv2.imwrite(str(temp_path), self.last_captured_frame)
            self.captured_pose_files[pose["key"]] = str(temp_path)

            # Move to next pose
            self.current_pose_idx += 1

            if self.current_pose_idx < len(self.capture_poses):
                # Show instruction for next pose
                next_pose = self.capture_poses[self.current_pose_idx]
                self.register_status_lbl.configure(
                    text=f"Pose {self.current_pose_idx + 1} of 5: {next_pose['label']} — {next_pose['desc']}", 
                    fg=self.accent_color
                )
            else:
                # All 5 poses captured successfully! Stop camera stream
                self.is_capturing = False
                self.cap.release()
                self.cap = None

                self.selected_image_path = self.captured_pose_files["front"]
                self.is_captured_image = True

                # Restore form buttons
                self.snap_btn.pack_forget()
                self.cancel_capture_btn.pack_forget()

                self.browse_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))
                self.capture_btn.pack(side="left", fill="x", expand=True, padx=(8, 0))

                # Display the review grid UI
                self.show_review_wizard()
                self.register_status_lbl.configure(text="All 5 poses captured! You can retake any pose or Register Profile.", fg=self.accent_color)

    def cancel_capture(self):
        self.is_capturing = False
        if self.cap is not None:
            self.cap.release()
            self.cap = None

        # Clean up any partial captures ONLY if we are NOT in edit/retake mode
        is_retake = hasattr(self, "retaking_pose_key") and self.retaking_pose_key is not None
        if not is_retake:
            if hasattr(self, "captured_pose_files") and self.captured_pose_files:
                for p in self.captured_pose_files.values():
                    try:
                        Path(p).unlink()
                    except Exception:
                        pass
                self.captured_pose_files = {}
            self.current_pose_idx = 0
            self.selected_image_path = None
            self.is_captured_image = False
            self.update_preview_image(None)
            self.register_status_lbl.configure(text="")
        else:
            self.retaking_pose_key = None
            # Return to review grid
            self.show_review_wizard()
            self.register_status_lbl.configure(text="Retake cancelled.", fg=self.accent_color)

        # Restore form buttons
        self.snap_btn.pack_forget()
        self.cancel_capture_btn.pack_forget()

        self.browse_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.capture_btn.pack(side="left", fill="x", expand=True, padx=(8, 0))

    def update_preview_image(self, file_path):
        # Pack the preview label back if it was hidden
        if hasattr(self, "review_frame") and self.review_frame:
            self.review_frame.destroy()
            self.review_frame = None
        self.preview_lbl.pack(fill="both", expand=True)

        if not file_path:
            self.preview_lbl.configure(image="", text="Image Preview")
            self.preview_image_ref = None
            self.img_path_lbl.configure(text="No image selected")
            return
        
        try:
            pil_img = Image.open(file_path)
            pil_img.thumbnail((320, 240), Image.Resampling.LANCZOS)
            tk_img = ImageTk.PhotoImage(pil_img)
            self.preview_lbl.configure(image=tk_img, text="")
            self.preview_image_ref = tk_img
            self.img_path_lbl.configure(text=Path(file_path).name)
        except Exception as e:
            self.preview_lbl.configure(image="", text=f"Error loading image:\n{e}")
            self.preview_image_ref = None
            self.img_path_lbl.configure(text="Invalid image file")

    def show_review_wizard(self):
        # Hide the static preview label
        self.preview_lbl.pack_forget()

        # Clean up any existing review frame
        if hasattr(self, "review_frame") and self.review_frame:
            try:
                self.review_frame.destroy()
            except Exception:
                pass
            self.review_frame = None

        # Find parent preview container frame
        parent_frame = self.preview_lbl.master
        
        self.review_frame = tk.Frame(parent_frame, bg="#0f172a")
        self.review_frame.pack(fill="both", expand=True)

        self.thumbnails_review = []

        # Render 5 horizontal rows (one for each pose) with edit icon buttons
        for pose in self.capture_poses:
            pose_key = pose["key"]
            path = self.captured_pose_files.get(pose_key)
            if not path or not Path(path).exists():
                continue

            row = tk.Frame(self.review_frame, bg="#0f172a")
            row.pack(fill="x", pady=4, padx=8)

            # Thumbnail
            tk_img = None
            try:
                pil_img = Image.open(path).resize((48, 36), Image.Resampling.LANCZOS)
                tk_img = ImageTk.PhotoImage(pil_img)
                self.thumbnails_review.append(tk_img)
            except Exception:
                pass

            img_lbl = tk.Label(row, bg="#0f172a")
            img_lbl.pack(side="left")
            if tk_img:
                img_lbl.configure(image=tk_img)
            else:
                img_lbl.configure(text="No Pic", font=("Segoe UI", 8, "italic"), fg=self.text_muted, width=6)

            # Pose Name Label
            pose_lbl = tk.Label(
                row,
                text=pose["label"],
                font=("Segoe UI", 10, "bold"),
                fg=self.text_light,
                bg="#0f172a",
                anchor="w"
            )
            pose_lbl.pack(side="left", padx=10, fill="x", expand=True)

            # Edit (Retake) Button
            edit_btn = tk.Button(
                row,
                text="✏️ Edit",
                font=("Segoe UI", 9, "bold"),
                fg=self.text_light,
                bg=self.border_color,
                activeforeground=self.text_light,
                activebackground="#475569",
                bd=0,
                cursor="hand2",
                padx=10,
                pady=4,
                command=lambda pk=pose_key: self.start_live_capture(retaking_pose_key=pk)
            )
            edit_btn.pack(side="right", padx=5)

        self.img_path_lbl.configure(text="5 poses loaded in wizard")

    def submit_registration(self):
        name = self.name_entry.get().strip()
        if not name:
            messagebox.showerror("Validation Error", "Please enter the person's name.")
            return

        is_multi_pose = hasattr(self, "captured_pose_files") and self.captured_pose_files
        
        if not is_multi_pose:
            if not hasattr(self, "selected_image_path") or not self.selected_image_path or not Path(self.selected_image_path).exists():
                messagebox.showerror("Validation Error", "Please choose or capture a face image.")
                return
            target_data = self.selected_image_path
        else:
            target_data = self.captured_pose_files

        self.set_form_state(tk.DISABLED)
        self.register_status_lbl.configure(text="Generating face embeddings (validation)...", fg=self.accent_color)
        self.root.update()

        threading.Thread(
            target=self.bg_register_validation,
            args=(name, target_data),
            daemon=True
        ).start()

    def bg_register_validation(self, name, target_data):
        try:
            # Case 1: Single image file (from Browsing or single capture fallback)
            if isinstance(target_data, (str, Path)):
                image_path = str(target_data)
                embedding = detect.build_face_embedding(image_path, detect_face=True)
                if embedding is None:
                    self.root.after(0, lambda: self.on_registration_failed("No face detected or image quality is insufficient. Please choose another photo with a clear frontal face view."))
                    return

                new_id = str(uuid.uuid4())
                name_slug = "".join(c for c in name.lower() if c.isalnum() or c in (" ", "_", "-")).replace(" ", "-")
                timestamp = int(time.time() * 1000)
                orig_suffix = Path(image_path).suffix or ".jpg"
                new_filename = f"{name_slug}-{timestamp}-{new_id[:8]}{orig_suffix}"
                dest_path = Path(detect.REGISTERED_FACES_DIR) / new_filename

                dest_path.parent.mkdir(parents=True, exist_ok=True)

                if hasattr(self, "is_captured_image") and self.is_captured_image:
                    Path(image_path).rename(dest_path)
                else:
                    shutil.copy2(image_path, dest_path)

                faces_json_path = Path(detect.REGISTERED_FACES_FILE)
                data = []
                if faces_json_path.exists():
                    try:
                        data = json.loads(faces_json_path.read_text(encoding="utf-8") or "[]")
                    except Exception:
                        pass

                data.append({
                    "id": new_id,
                    "name": name,
                    "image_path": f"registered-face-images/{new_filename}",
                    "file_name": new_filename,
                    "created_at": timestamp
                })

                faces_json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

            # Case 2: Multi-pose dictionary (from live capture wizard)
            else:
                pose_files = target_data
                # We require at least the 'front' view to successfully detect a face.
                front_path = pose_files.get("front")
                if not front_path or not Path(front_path).exists():
                    self.root.after(0, lambda: self.on_registration_failed("Missing Front View capture. Please try again."))
                    return

                front_emb = detect.build_face_embedding(front_path, detect_face=True)
                if front_emb is None:
                    self.root.after(0, lambda: self.on_registration_failed("No face detected in 'Look Front' pose. Please ensure you are looking straight at the camera and your face is visible."))
                    return

                # Validate other poses (but make it resilient — if a side profile fails, just warn and skip it)
                valid_pose_files = []
                for pose_key in ["front", "left", "right", "up", "down"]:
                    path = pose_files.get(pose_key)
                    if not path or not Path(path).exists():
                        continue
                    
                    # Front is already validated, check others
                    if pose_key == "front":
                        valid_pose_files.append((pose_key, path))
                    else:
                        emb = detect.build_face_embedding(path, detect_face=True)
                        if emb is not None:
                            valid_pose_files.append((pose_key, path))
                        else:
                            print(f"[REGISTRATION] Skipping pose '{pose_key}': no face detected (YuNet).")
                            try:
                                Path(path).unlink()
                            except Exception:
                                pass

                new_id = str(uuid.uuid4())
                name_slug = "".join(c for c in name.lower() if c.isalnum() or c in (" ", "_", "-")).replace(" ", "-")
                timestamp = int(time.time() * 1000)

                saved_filenames = []
                saved_rel_paths = []

                # Copy valid poses to registered face images directory
                Path(detect.REGISTERED_FACES_DIR).mkdir(parents=True, exist_ok=True)
                for pose_key, path in valid_pose_files:
                    orig_suffix = Path(path).suffix or ".jpg"
                    new_filename = f"{name_slug}-{timestamp}-{pose_key}-{new_id[:8]}{orig_suffix}"
                    dest_path = Path(detect.REGISTERED_FACES_DIR) / new_filename
                    
                    Path(path).rename(dest_path)
                    saved_filenames.append(new_filename)
                    saved_rel_paths.append(f"registered-face-images/{new_filename}")

                faces_json_path = Path(detect.REGISTERED_FACES_FILE)
                data = []
                if faces_json_path.exists():
                    try:
                        data = json.loads(faces_json_path.read_text(encoding="utf-8") or "[]")
                    except Exception:
                        pass

                data.append({
                    "id": new_id,
                    "name": name,
                    "image_paths": saved_rel_paths,
                    "file_names": saved_filenames,
                    "created_at": timestamp
                })

                faces_json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

            detect._REGISTRY_MTIME = None

            self.is_captured_image = False
            self.selected_image_path = None
            if hasattr(self, "captured_pose_files"):
                self.captured_pose_files = {}

            self.root.after(0, lambda: self.on_registration_success(name))

        except Exception as e:
            self.root.after(0, lambda: self.on_registration_failed(f"Registration error: {e}"))

    def on_registration_failed(self, error_msg):
        messagebox.showerror("Face Registration Failed", error_msg)
        self.set_form_state(tk.NORMAL)
        self.register_status_lbl.configure(text="")

    def on_registration_success(self, name):
        messagebox.showinfo("Success", f"Successfully registered profile for: {name}")
        self.name_entry.delete(0, tk.END)
        self.clear_temp_image()
        self.update_preview_image(None)
        self.show_people_registry_page()

    def set_form_state(self, state):
        self.name_entry.configure(state=state)
        self.browse_btn.configure(state=state)
        self.capture_btn.configure(state=state)
        self.register_btn.configure(state=state)
        self.back_btn.configure(state=state)

    def delete_profile(self, profile):
        name = profile.get("name")
        confirm = messagebox.askyesno("Confirm Deletion", f"Are you sure you want to delete profile for '{name}'?")
        if not confirm:
            return

        try:
            # Delete single or multiple files
            file_names = profile.get("file_names") or []
            if profile.get("file_name"):
                file_names.append(profile.get("file_name"))

            for fn in file_names:
                img_path = Path(detect.REGISTERED_FACES_DIR) / fn
                if img_path.exists():
                    try:
                        img_path.unlink()
                    except Exception:
                        pass

            faces_json_path = Path(detect.REGISTERED_FACES_FILE)
            if faces_json_path.exists():
                try:
                    data = json.loads(faces_json_path.read_text(encoding="utf-8") or "[]")
                except Exception:
                    data = []
            else:
                data = []

            updated_data = [p for p in data if p.get("id") != profile.get("id")]
            faces_json_path.write_text(json.dumps(updated_data, indent=2, ensure_ascii=False), encoding="utf-8")

            detect._REGISTRY_MTIME = None

            messagebox.showinfo("Deleted", f"Successfully deleted profile for: {name}")
            self.show_people_registry_page()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete profile: {e}")

    def delete_session(self, session_id):
        confirm = messagebox.askyesno("Delete Session", "Are you sure you want to delete this session and all its associated recordings, alert clips, and screenshots?")
        if not confirm:
            return

        try:
            sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
            alerts_path = Path(detect.LOCAL_ALERTS_FILE)
            
            sessions = []
            alerts = []
            if sessions_path.exists():
                try:
                    sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
                except Exception:
                    pass
            if alerts_path.exists():
                try:
                    alerts = json.loads(alerts_path.read_text(encoding="utf-8") or "[]")
                except Exception:
                    pass

            session_to_delete = None
            for s in sessions:
                if s.get("session_id") == session_id:
                    session_to_delete = s
                    break

            if session_to_delete:
                video_rel_path = session_to_delete.get("video_path")
                if video_rel_path:
                    full_video_path = Path(__file__).resolve().parent / video_rel_path
                    if full_video_path.exists():
                        try:
                            full_video_path.unlink()
                        except Exception as e:
                            print(f"Error unlinking session video: {e}")

            session_alerts = [a for a in alerts if a.get("session_id") == session_id]
            for a in session_alerts:
                snap_path = a.get("screenshot_path")
                if snap_path:
                    full_snap_path = Path(__file__).resolve().parent / snap_path
                    if full_snap_path.exists():
                        try:
                            full_snap_path.unlink()
                        except Exception as e:
                            print(f"Error unlinking alert screenshot: {e}")
                
                alert_vid_path = a.get("video_path")
                if alert_vid_path:
                    full_alert_vid_path = Path(__file__).resolve().parent / alert_vid_path
                    if full_alert_vid_path.exists():
                        try:
                            full_alert_vid_path.unlink()
                        except Exception as e:
                            print(f"Error unlinking alert video clip: {e}")

            updated_sessions = [s for s in sessions if s.get("session_id") != session_id]
            updated_alerts = [a for a in alerts if a.get("session_id") != session_id]

            sessions_path.write_text(json.dumps(updated_sessions, indent=2, ensure_ascii=False), encoding="utf-8")
            alerts_path.write_text(json.dumps(updated_alerts, indent=2, ensure_ascii=False), encoding="utf-8")

            # Clean up session_misc.json and its screenshot files
            misc_path = Path(detect.SESSION_MISC_FILE)
            if misc_path.exists():
                try:
                    misc_records = json.loads(misc_path.read_text(encoding="utf-8") or "[]")
                    for mr in misc_records:
                        if mr.get("session_id") == session_id:
                            path = mr.get("screenshot_path")
                            if path:
                                full_path = Path(__file__).resolve().parent / path
                                if full_path.exists():
                                    try:
                                        full_path.unlink()
                                    except Exception:
                                        pass
                    updated_misc = [mr for mr in misc_records if mr.get("session_id") != session_id]
                    misc_path.write_text(json.dumps(updated_misc, indent=2, ensure_ascii=False), encoding="utf-8")
                except Exception as e:
                    print(f"Error deleting session misc records: {e}")

            messagebox.showinfo("Success", "Session deleted successfully.")
            self.show_sessions_page()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete session: {e}")

    def delete_recording(self, session_id):
        confirm = messagebox.askyesno("Delete Video Recording", "Are you sure you want to delete the video file for this recording? This will free up disk space while preserving session analytics.")
        if not confirm:
            return

        try:
            sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
            sessions = []
            if sessions_path.exists():
                try:
                    sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
                except Exception:
                    pass

            for s in sessions:
                if s.get("session_id") == session_id:
                    video_rel_path = s.get("video_path")
                    if video_rel_path:
                        full_video_path = Path(__file__).resolve().parent / video_rel_path
                        if full_video_path.exists():
                            try:
                                full_video_path.unlink()
                            except Exception as e:
                                print(f"Error unlinking session video: {e}")
                        s["video_path"] = ""

            sessions_path.write_text(json.dumps(sessions, indent=2, ensure_ascii=False), encoding="utf-8")
            messagebox.showinfo("Success", "Video recording file deleted successfully.")
            self.show_recordings_page()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete recording file: {e}")

    def get_alert_session_identity_key(self, alert):
        status = alert.get("recognition_status")
        reg_id = alert.get("registry_id")
        ident_key = alert.get("identity_key")
        track_id = alert.get("track_id")
        if status == "registered" and reg_id:
            return f"registered:{reg_id}"
        elif status == "partial" and reg_id:
            return f"partial:{reg_id}"
        else:
            return f"unknown:{ident_key or track_id}"

    def aggregate_session_alerts(self, alerts):
        grouped = {}
        for alert in alerts:
            key = self.get_alert_session_identity_key(alert)
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(alert)

        aggregated = []
        for key, group in grouped.items():
            first_seen = 9999999999999
            last_seen = 0
            for a in group:
                ts = a.get("timestamp") or a.get("start_timestamp") or a.get("first_seen_at")
                if ts:
                    first_seen = min(first_seen, ts)
                ts_last = a.get("end_timestamp") or a.get("last_seen_at") or a.get("timestamp")
                if ts_last:
                    last_seen = max(last_seen, ts_last)

            if first_seen == 9999999999999:
                first_seen = None
            if last_seen == 0:
                last_seen = None

            total_duration = 0
            for a in group:
                dur = a.get("duration_ms") or a.get("total_duration_ms")
                if dur:
                    total_duration += dur
                elif first_seen and last_seen:
                    total_duration = max(total_duration, last_seen - first_seen)

            screenshot = None
            snapshots = []
            video = None
            for a in group:
                if not screenshot:
                    screenshot = a.get("screenshot_path")
                if not video:
                    video = a.get("video_path")
                paths = a.get("snapshot_paths")
                if isinstance(paths, list):
                    snapshots.extend(paths)
                elif a.get("screenshot_path"):
                    snapshots.append(a.get("screenshot_path"))

            snapshots = list(set([s for s in snapshots if s]))

            person_name = None
            for a in group:
                if a.get("person_name"):
                    person_name = a.get("person_name")
                    break

            rep = group[0]
            aggregated.append({
                "person_name": person_name,
                "cls": rep.get("cls"),
                "recognition_status": rep.get("recognition_status"),
                "suspicious": any(a.get("suspicious") for a in group),
                "first_seen_at": first_seen,
                "last_seen_at": last_seen,
                "appearance_count": sum(a.get("appearance_count") or 1 for a in group),
                "total_duration_ms": total_duration,
                "screenshot_path": screenshot,
                "snapshot_paths": snapshots,
                "video_path": video,
                "track_id": rep.get("track_id"),
                "identity_key": rep.get("identity_key") or key
            })
        return aggregated

    def summarize_session_locally(self, session, all_alerts):
        session_id = session.get("session_id")
        raw_alerts = [a for a in all_alerts if a.get("session_id") == session_id]
        aggregated_alerts = self.aggregate_session_alerts(raw_alerts)

        total_detections = len([a for a in aggregated_alerts if a.get("cls") == "person"])
        suspicious_detections = len([a for a in aggregated_alerts if a.get("cls") == "person" and a.get("suspicious")])
        registered_detections = len([a for a in aggregated_alerts if a.get("cls") == "person" and a.get("recognition_status") == "registered"])
        unknown_detections = len([a for a in aggregated_alerts if a.get("cls") == "person" and a.get("recognition_status") == "unknown"])

        is_active = (self.is_running and self.session_id == session_id)
        status_str = "active" if is_active else "completed"

        started_at = session.get("started_at") or session.get("started_timestamp")
        last_activity = started_at
        for a in raw_alerts:
            ts = a.get("end_timestamp") or a.get("last_seen_at") or a.get("timestamp")
            if ts:
                last_activity = max(last_activity, ts)
        
        presence_duration = 0
        if started_at and last_activity:
            presence_duration = max(0, last_activity - started_at)

        registered_people = list(set([a.get("person_name") for a in aggregated_alerts if a.get("recognition_status") == "registered" and a.get("person_name")]))

        if unknown_detections > 10:
            risk_level = "high"
        elif unknown_detections >= 6:
            risk_level = "medium"
        else:
            risk_level = "low"

        video_count = len([a for a in aggregated_alerts if a.get("video_path")])
        
        unique_snaps = set()
        for a in aggregated_alerts:
            if a.get("screenshot_path"):
                unique_snaps.add(a.get("screenshot_path"))
            for s in (a.get("snapshot_paths") or []):
                unique_snaps.add(s)
        snapshot_count = len(unique_snaps)

        def fmt_dur(ms):
            sec = int(ms / 1000)
            if sec < 60:
                return f"{sec}s"
            m = sec // 60
            s = sec % 60
            if m < 60:
                return f"{m}m {s}s" if s else f"{m}m"
            h = m // 60
            rem_m = m % 60
            return f"{h}h {rem_m}m" if rem_m else f"{h}h"

        def fmt_time(ts):
            if not ts:
                return "unknown time"
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts / 1000.0))

        def fmt_list(lst):
            if not lst:
                return ""
            if len(lst) == 1:
                return lst[0]
            if len(lst) == 2:
                return f"{lst[0]} and {lst[1]}"
            return f"{', '.join(lst[:-1])}, and {lst[-1]}"

        headline = f"The detector recorded {total_detections} identities during a {fmt_dur(presence_duration)} session."
        if registered_people and unknown_detections:
            headline = f"{fmt_list(registered_people)} appeared alongside {unknown_detections} unknown identities during a {fmt_dur(presence_duration)} session."
        elif registered_people:
            registered_appearances = sum(a.get("appearance_count") or 1 for a in aggregated_alerts if a.get("recognition_status") == "registered")
            headline = f"{fmt_list(registered_people)} accounted for {registered_appearances} appearances in a {fmt_dur(presence_duration)} session."
        elif unknown_detections:
            unknown_appearances = sum(a.get("appearance_count") or 1 for a in aggregated_alerts if a.get("recognition_status") == "unknown")
            headline = f"{unknown_detections} unknown identities generated {unknown_appearances} suspicious appearances across a {fmt_dur(presence_duration)} session."

        status_clause = "is still active" if is_active else f"finished with its last recorded activity at {fmt_time(last_activity)}"
        narrative = f"This session started at {fmt_time(started_at)} and {status_clause}."
        
        if registered_people:
            narrative += f" {fmt_list(registered_people)} accounted for {len(registered_people)} registered identities across {len([a for a in aggregated_alerts if a.get('recognition_status') == 'registered'])} registered alerts."
        if unknown_detections:
            unknown_appearances = sum(a.get("appearance_count") or 1 for a in aggregated_alerts if a.get("recognition_status") == "unknown")
            narrative += f" {unknown_detections} unknown identities were tracked across {unknown_appearances} appearances, with {suspicious_detections} flagged as suspicious detections."
        if video_count or snapshot_count:
            narrative += f" The session kept {video_count} saved video clips and {snapshot_count} snapshots."

        highlights = []
        registered_alerts_only = [a for a in aggregated_alerts if a.get("recognition_status") == "registered"]
        if registered_alerts_only:
            top_registered = max(registered_alerts_only, key=lambda a: (a.get("appearance_count") or 1, a.get("total_duration_ms") or 0))
            highlights.append(f"{top_registered.get('person_name')} was the strongest registered match with {top_registered.get('appearance_count')} appearances over {fmt_dur(top_registered.get('total_duration_ms'))}.")

        unknown_alerts_only = [a for a in aggregated_alerts if a.get("recognition_status") == "unknown"]
        if unknown_alerts_only:
            top_unknown = max(unknown_alerts_only, key=lambda a: (a.get("total_duration_ms") or 0, a.get("appearance_count") or 1))
            highlights.append(f"The longest unknown presence lasted {fmt_dur(top_unknown.get('total_duration_ms'))} and peaked at track {top_unknown.get('track_id') or 'N/A'}.")

        highlights.append(f"Risk level is {risk_level.upper()} with {unknown_detections} unknown identities recorded in this session.")

        return {
            "session_id": session_id,
            "status": status_str,
            "started_at": started_at,
            "last_activity_at": last_activity,
            "risk_level": risk_level,
            "total_detections": total_detections,
            "suspicious_detections": suspicious_detections,
            "registered_detections": registered_detections,
            "unknown_detections": unknown_detections,
            "registered_people": registered_people,
            "video_count": video_count,
            "snapshot_count": snapshot_count,
            "duration_ms": presence_duration,
            "headline": headline,
            "narrative": narrative,
            "highlights": highlights[:3],
            "alerts": aggregated_alerts
        }

    def show_sessions_page(self):
        self.clear_temp_image()
        self.clear_container()
        self.root.geometry("1920x1080")

        # Split layout configuration
        self.main_container.columnconfigure(0, weight=1, uniform="sessions_layout")
        self.main_container.columnconfigure(1, weight=1, uniform="sessions_layout")
        self.main_container.rowconfigure(0, weight=1)

        # Left Column: Sessions List
        left_pane = tk.Frame(self.main_container, bg=self.bg_color)
        left_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 15))

        # Create a header row in left pane for title and Delete All button
        title_row = tk.Frame(left_pane, bg=self.bg_color)
        title_row.pack(fill="x", pady=(0, 20))

        title_lbl = tk.Label(
            title_row,
            text="Historical Sessions",
            font=("Segoe UI", 20, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        title_lbl.pack(side="left", anchor="w")

        del_all_btn = tk.Button(
            title_row,
            text="Delete All",
            font=("Segoe UI", 9, "bold"),
            fg="#f8fafc",
            bg="#ef4444",
            activeforeground="#f8fafc",
            activebackground="#dc2626",
            bd=0,
            cursor="hand2",
            padx=10,
            pady=4,
            command=self.delete_all_sessions
        )
        del_all_btn.pack(side="right", padx=(10, 0))

        list_card = tk.Frame(left_pane, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        list_card.pack(fill="both", expand=True)

        # Setup scrollable frame
        canvas = tk.Canvas(list_card, bg=self.panel_color, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_card, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=self.panel_color)
        
        def _configure_canvas(event):
            canvas.itemconfig(canvas_window, width=event.width)
        canvas.bind("<Configure>", _configure_canvas)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side="right", fill="y", pady=10)

        # Enable mouse scroll when hover
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        # Right Column: Session Summary Detail Card
        self.right_pane = tk.Frame(self.main_container, bg=self.bg_color)
        self.right_pane.grid(row=0, column=1, sticky="nsew", padx=(15, 0))

        detail_title = tk.Label(
            self.right_pane,
            text="Session Intelligence Detail",
            font=("Segoe UI", 24, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        detail_title.pack(anchor="w", pady=(0, 20))

        self.detail_card = tk.Frame(self.right_pane, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        self.detail_card.pack(fill="both", expand=True)

        self.empty_detail_lbl = tk.Label(
            self.detail_card,
            text="Select a session from the list on the left to view AI narrative and incident details.",
            font=("Segoe UI", 12, "italic"),
            fg=self.text_muted,
            bg=self.panel_color,
            wraplength=350
        )
        self.empty_detail_lbl.pack(expand=True, pady=40)

        # Load sessions from JSON
        sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
        alerts_path = Path(detect.LOCAL_ALERTS_FILE)
        sessions = []
        alerts = []

        if sessions_path.exists():
            try:
                sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
            except Exception:
                sessions = []
        if alerts_path.exists():
            try:
                alerts = json.loads(alerts_path.read_text(encoding="utf-8") or "[]")
            except Exception:
                alerts = []

        # Back to Dashboard row at bottom of Left Pane
        back_btn = tk.Button(
            left_pane,
            text="Back to Dashboard",
            font=("Segoe UI", 12, "bold"),
            fg=self.text_light,
            bg="#475569",
            activeforeground=self.text_light,
            activebackground="#334155",
            bd=0,
            cursor="hand2",
            padx=20,
            pady=10,
            command=self.show_dashboard_page
        )
        back_btn.pack(fill="x", pady=(15, 0))

        if not sessions:
            empty_lbl = tk.Label(
                scrollable_frame,
                text="No recorded sessions found.",
                font=("Segoe UI", 11, "italic"),
                fg=self.text_muted,
                bg=self.panel_color
            )
            empty_lbl.pack(pady=40, fill="x")
        else:
            for idx, session in enumerate(sessions):
                summary = self.summarize_session_locally(session, alerts)
                
                row_frame = tk.Frame(scrollable_frame, bg=self.panel_color, cursor="hand2")
                row_frame.pack(fill="x", pady=2)
                
                def select_handler(e, s=session):
                    self.display_session_detail(s, alerts)

                row_frame.bind("<Button-1>", select_handler)

                # Pack delete button first on the right side
                del_btn = tk.Label(
                    row_frame,
                    text="🗑",
                    font=("Segoe UI", 12),
                    fg="#ef4444",
                    bg=self.panel_color,
                    cursor="hand2"
                )
                del_btn.pack(side="right", padx=15, pady=10)
                del_btn.bind("<Button-1>", lambda e, s_id=session.get("session_id"): self.delete_session(s_id))

                time_str = f"{session.get('date')} {session.get('time')}"
                date_lbl = tk.Label(
                    row_frame,
                    text=time_str,
                    font=("Segoe UI", 11, "bold"),
                    fg=self.text_light,
                    bg=self.panel_color,
                    anchor="w",
                    cursor="hand2"
                )
                date_lbl.pack(anchor="w", padx=15, pady=(8, 2))
                date_lbl.bind("<Button-1>", select_handler)

                ms = summary.get("duration_ms") or 0
                sec = int(ms / 1000)
                dur_str = f"{sec}s" if sec < 60 else f"{sec // 60}m"
                stat_str = f"Detections: {summary.get('total_detections')} | Duration: {dur_str}"

                risk = summary.get("risk_level").upper()
                risk_color = self.accent_color if risk == "LOW" else (self.danger_color if risk == "HIGH" else "#eab308")

                sub_frame = tk.Frame(row_frame, bg=self.panel_color, cursor="hand2")
                sub_frame.pack(fill="x", padx=15, pady=(0, 8))
                sub_frame.bind("<Button-1>", select_handler)

                desc_lbl = tk.Label(
                    sub_frame,
                    text=stat_str,
                    font=("Segoe UI", 9),
                    fg=self.text_muted,
                    bg=self.panel_color,
                    anchor="w",
                    cursor="hand2"
                )
                desc_lbl.pack(side="left")
                desc_lbl.bind("<Button-1>", select_handler)

                risk_lbl = tk.Label(
                    sub_frame,
                    text=f"  ● {risk} RISK",
                    font=("Segoe UI", 9, "bold"),
                    fg=risk_color,
                    bg=self.panel_color,
                    cursor="hand2"
                )
                risk_lbl.pack(side="left")
                risk_lbl.bind("<Button-1>", select_handler)

                if idx < len(sessions) - 1:
                    sep = tk.Frame(scrollable_frame, bg=self.border_color, height=1)
                    sep.pack(fill="x", padx=10, pady=2)

    def display_session_detail(self, session, alerts):
        for widget in self.detail_card.winfo_children():
            widget.destroy()

        summary = self.summarize_session_locally(session, alerts)
        
        canvas = tk.Canvas(self.detail_card, bg=self.panel_color, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.detail_card, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=self.panel_color)
        
        def _configure_canvas(event):
            canvas.itemconfig(canvas_window, width=event.width)
        canvas.bind("<Configure>", _configure_canvas)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side="right", fill="y", pady=10)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        # Header Container
        header_row = tk.Frame(scrollable_frame, bg=self.panel_color)
        header_row.pack(fill="x", padx=15, pady=(10, 15))

        title_col = tk.Frame(header_row, bg=self.panel_color)
        title_col.pack(side="left", fill="y")

        # Delete Session Button in detailed view
        del_btn = tk.Button(
            header_row,
            text="Delete Session",
            font=("Segoe UI", 10, "bold"),
            fg="#f8fafc",
            bg="#ef4444",
            activeforeground="#f8fafc",
            activebackground="#dc2626",
            bd=0,
            cursor="hand2",
            padx=12,
            pady=6,
            command=lambda: self.delete_session(session.get("session_id"))
        )
        del_btn.pack(side="right", padx=15, anchor="center")

        short_id = session.get("session_id")[:8]
        id_lbl = tk.Label(
            title_col,
            text=f"Session #{short_id}",
            font=("Segoe UI", 16, "bold"),
            fg=self.text_light,
            bg=self.panel_color
        )
        id_lbl.pack(anchor="w")

        # Sub-header with time
        time_str = f"{session.get('date')} at {session.get('time')}"
        time_lbl = tk.Label(
            title_col,
            text=time_str,
            font=("Segoe UI", 9),
            fg=self.text_muted,
            bg=self.panel_color
        )
        time_lbl.pack(anchor="w", pady=(2, 0))

        # Badges
        badges_col = tk.Frame(header_row, bg=self.panel_color)
        badges_col.pack(side="right", fill="y")

        risk = summary.get("risk_level").upper()
        risk_color = self.accent_color if risk == "LOW" else (self.danger_color if risk == "HIGH" else "#eab308")
        
        risk_badge = tk.Frame(badges_col, bg=risk_color, padx=8, pady=2)
        risk_badge.pack(side="right", padx=4)
        
        risk_lbl = tk.Label(
            risk_badge,
            text=f"{risk} RISK",
            font=("Segoe UI", 8, "bold"),
            fg=self.text_light,
            bg=risk_color
        )
        risk_lbl.pack()

        status = summary.get("status").upper()
        status_color = self.accent_color if status == "ACTIVE" else "#475569"
        
        status_badge = tk.Frame(badges_col, bg=status_color, padx=8, pady=2)
        status_badge.pack(side="right", padx=4)
        
        status_lbl = tk.Label(
            status_badge,
            text=status,
            font=("Segoe UI", 8, "bold"),
            fg=self.text_light,
            bg=status_color
        )
        status_lbl.pack()

        # Check if full session video recording exists
        video_rel_path = session.get("video_path")
        has_session_video = False
        full_session_video_path = None
        if video_rel_path:
            full_session_video_path = Path(__file__).resolve().parent / video_rel_path
            if full_session_video_path.exists():
                has_session_video = True

        if has_session_video:
            # Recording card container
            rec_card = tk.Frame(scrollable_frame, bg="#0f172a", highlightbackground=self.border_color, highlightthickness=1)
            rec_card.pack(fill="x", padx=15, pady=(0, 15))

            top_row = tk.Frame(rec_card, bg="#0f172a")
            top_row.pack(fill="x")

            rec_lbl = tk.Label(
                top_row,
                text="Full Surveillance Video Recording Available",
                font=("Segoe UI", 10, "bold"),
                fg=self.text_light,
                bg="#0f172a"
            )
            rec_lbl.pack(side="left", padx=15, pady=12)

            player_container = tk.Frame(rec_card, bg="#0f172a")

            def toggle_session_video():
                if player_container.winfo_children():
                    # Close player
                    for w in player_container.winfo_children():
                        w.destroy()
                    player_container.pack_forget()
                    play_rec_btn.configure(text="▶ Play Recording", bg=self.accent_color)
                    if hasattr(self, 'active_video_player') and self.active_video_player:
                        try:
                            self.active_video_player.destroy_player()
                        except Exception:
                            pass
                        self.active_video_player = None
                else:
                    # Open player
                    if hasattr(self, 'active_video_player') and self.active_video_player:
                        try:
                            self.active_video_player.destroy_player()
                        except Exception:
                            pass
                        self.active_video_player = None

                    player_container.pack(fill="x", padx=15, pady=(0, 12))

                    # Create player
                    player = EmbeddedVideoPlayer(
                        player_container, 
                        str(full_session_video_path), 
                        bg_color="#0f172a", 
                        border_color=self.border_color,
                        text_light=self.text_light,
                        text_muted=self.text_muted,
                        width=320,
                        height=240,
                        scores_timeline=session.get("scores_timeline", [])
                    )
                    player.pack(fill="x")
                    self.active_video_player = player
                    play_rec_btn.configure(text="✕ Close Recording", bg=self.danger_color)
                    
                    # Override player's close button to use this toggle function
                    player.close_btn.configure(command=toggle_session_video)

            play_rec_btn = tk.Button(
                top_row,
                text="▶ Play Recording",
                font=("Segoe UI", 9, "bold"),
                fg=self.text_light,
                bg=self.accent_color,
                activeforeground=self.text_light,
                activebackground=self.accent_hover,
                bd=0,
                cursor="hand2",
                padx=12,
                pady=4,
                command=toggle_session_video
            )
            play_rec_btn.pack(side="right", padx=15, pady=12)

        # AI Summary Card
        summary_card = tk.Frame(scrollable_frame, bg="#0f172a", highlightbackground=self.border_color, highlightthickness=1)
        summary_card.pack(fill="x", padx=15, pady=(0, 15))

        ai_header = tk.Label(
            summary_card,
            text="AI INCIDENT REPORT",
            font=("Segoe UI", 9, "bold"),
            fg="#38bdf8", # Sky blue accent
            bg="#0f172a"
        )
        ai_header.pack(anchor="w", padx=15, pady=(12, 4))

        headline_lbl = tk.Label(
            summary_card,
            text=summary.get("headline"),
            font=("Segoe UI", 12, "bold"),
            fg=self.text_light,
            bg="#0f172a",
            wraplength=420,
            justify="left"
        )
        headline_lbl.pack(anchor="w", padx=15, pady=(0, 8))

        narrative_lbl = tk.Label(
            summary_card,
            text=summary.get("narrative"),
            font=("Segoe UI", 10),
            fg=self.text_muted,
            bg="#0f172a",
            wraplength=420,
            justify="left"
        )
        narrative_lbl.pack(anchor="w", padx=15, pady=(0, 15))

        # Highlights Section
        highlights_title = tk.Label(
            scrollable_frame,
            text="KEY TIMELINE & HIGHLIGHTS",
            font=("Segoe UI", 10, "bold"),
            fg=self.text_muted,
            bg=self.panel_color
        )
        highlights_title.pack(anchor="w", padx=15, pady=(5, 5))

        highlights_card = tk.Frame(scrollable_frame, bg="#0f172a", highlightbackground=self.border_color, highlightthickness=1)
        highlights_card.pack(fill="x", padx=15, pady=(0, 15))

        highlights_list = summary.get("highlights", [])
        if not highlights_list:
            no_hls = tk.Label(
                highlights_card,
                text="No highlights recorded for this session.",
                font=("Segoe UI", 10, "italic"),
                fg=self.text_muted,
                bg="#0f172a"
            )
            no_hls.pack(anchor="w", padx=15, pady=12)
        else:
            for hl in highlights_list:
                hl_row = tk.Frame(highlights_card, bg="#0f172a")
                hl_row.pack(fill="x", padx=15, pady=6)

                dot = tk.Label(hl_row, text="●", font=("Segoe UI", 10), fg="#38bdf8", bg="#0f172a")
                dot.pack(side="left", anchor="n", padx=(0, 8))

                txt = tk.Label(
                    hl_row,
                    text=hl,
                    font=("Segoe UI", 9),
                    fg=self.text_light,
                    bg="#0f172a",
                    wraplength=410,
                    justify="left"
                )
                txt.pack(side="left", fill="x", expand=True)

        # Detections Grid Section
        detections_title = tk.Label(
            scrollable_frame,
            text="DETECTION PROFILE CARDS",
            font=("Segoe UI", 10, "bold"),
            fg=self.text_muted,
            bg=self.panel_color
        )
        detections_title.pack(anchor="w", padx=15, pady=(5, 5))

        self.session_thumbnails_refs = []
        alerts_list = summary.get("alerts", [])

        if not alerts_list:
            no_dets = tk.Label(
                scrollable_frame,
                text="No identity details available.",
                font=("Segoe UI", 10, "italic"),
                fg=self.text_muted,
                bg=self.panel_color
            )
            no_dets.pack(anchor="w", padx=15, pady=5)
        else:
            for idx, alert in enumerate(alerts_list):
                # Beautiful Card Frame for each detection
                det_card = tk.Frame(scrollable_frame, bg="#0f172a", highlightbackground=self.border_color, highlightthickness=1)
                det_card.pack(fill="x", padx=15, pady=6)

                # Configure grid inside the card
                det_card.columnconfigure(0, weight=0) # Image column
                det_card.columnconfigure(1, weight=1) # Metadata column

                screenshot_path = alert.get("screenshot_path")
                if not screenshot_path:
                    misc_path = Path(detect.SESSION_MISC_FILE)
                    if misc_path.exists():
                        try:
                            misc_records = json.loads(misc_path.read_text(encoding="utf-8") or "[]")
                            for mr in misc_records:
                                if mr.get("session_id") == session.get("session_id") and mr.get("track_id") == alert.get("track_id"):
                                    screenshot_path = mr.get("screenshot_path")
                                    break
                        except Exception:
                            pass

                tk_img = None
                if screenshot_path:
                    # Resolve path
                    full_snapshot_path = Path(__file__).resolve().parent / screenshot_path

                    if full_snapshot_path.exists():
                        try:
                            pil_img = Image.open(full_snapshot_path)
                            pil_img = pil_img.resize((120, 120), Image.Resampling.LANCZOS)
                            tk_img = ImageTk.PhotoImage(pil_img)
                            self.session_thumbnails_refs.append(tk_img)
                        except Exception as e:
                            print(f"Error loading session crop: {e}")

                # Image Slot Frame
                img_frame = tk.Frame(det_card, bg="#0f172a", width=122, height=122, highlightbackground=self.border_color, highlightthickness=1)
                img_frame.grid(row=0, column=0, padx=12, pady=12)
                img_frame.pack_propagate(False)

                img_lbl = tk.Label(img_frame, bg="#0f172a")
                img_lbl.pack(fill="both", expand=True)

                if tk_img:
                    img_lbl.configure(image=tk_img)
                else:
                    img_lbl.configure(
                        text="No Image",
                        font=("Segoe UI", 9, "italic"),
                        fg=self.text_muted,
                        bg="#0b1329"
                    )

                # Info Panel Column
                info_col = tk.Frame(det_card, bg="#0f172a")
                info_col.grid(row=0, column=1, sticky="nsew", padx=(0, 12), pady=12)

                # Title Row (Name and Badge)
                title_row = tk.Frame(info_col, bg="#0f172a")
                title_row.pack(fill="x", anchor="w", pady=(0, 8))

                cls_name = alert.get("cls") or ""
                weapon_classes = {"knife", "Gun", "grenade", "explosion", "baseball bat", "scissors", "bottle"}
                if cls_name and cls_name != "person":
                    # Weapon/object alert — show proper object name, not "Unknown Person"
                    display_names = {
                        "Gun": "Weapon Detected — Gun",
                        "knife": "Weapon Detected — Knife",
                        "grenade": "Weapon Detected — Grenade",
                        "explosion": "Explosion / Threat Detected",
                        "baseball bat": "Weapon Detected — Bat",
                        "scissors": "Weapon Detected — Scissors",
                        "bottle": "Object Detected — Bottle",
                    }
                    name_str = display_names.get(cls_name, f"Object Detected — {cls_name}")
                else:
                    name_str = alert.get("person_name") or alert.get("label") or "Unknown Person"

                name_lbl = tk.Label(
                    title_row,
                    text=name_str,
                    font=("Segoe UI", 12, "bold"),
                    fg=self.text_light,
                    bg="#0f172a"
                )
                name_lbl.pack(side="left", anchor="w")

                # Determine badge details
                status_text = "UNKNOWN"
                badge_bg = "#475569" # Gray default
                
                rec_status = alert.get("recognition_status")
                cls_name = alert.get("cls")
                
                if rec_status == "registered":
                    status_text = "REGISTERED"
                    badge_bg = self.accent_color # Emerald
                elif rec_status == "unregistered":
                    status_text = "UNREGISTERED"
                    badge_bg = "#eab308" # Amber
                elif alert.get("suspicious"):
                    status_text = "SUSPICIOUS"
                    badge_bg = self.danger_color # Red
                elif cls_name and cls_name != "person":
                    status_text = cls_name.upper()
                    badge_bg = self.danger_color if cls_name in ["knife", "scissors", "gun"] else "#6366f1"
                
                badge_frame = tk.Frame(title_row, bg=badge_bg, padx=6, pady=1)
                badge_frame.pack(side="left", padx=8)
                
                badge_lbl = tk.Label(
                    badge_frame,
                    text=status_text,
                    font=("Segoe UI", 8, "bold"),
                    fg="#f8fafc",
                    bg=badge_bg
                )
                badge_lbl.pack()

                # Stats Grid (2x2)
                stats_grid = tk.Frame(info_col, bg="#0f172a")
                stats_grid.pack(fill="x", anchor="w")
                stats_grid.columnconfigure(0, weight=1)
                stats_grid.columnconfigure(1, weight=1)

                ms = alert.get("total_duration_ms") or 0
                sec = int(ms / 1000)
                dur_str = f"{sec}s" if sec < 60 else f"{sec // 60}m {sec % 60}s"
                if not dur_str or dur_str == "0s":
                    dur_str = "Under 1s"

                first_seen = alert.get("first_seen_at")
                last_seen = alert.get("last_seen_at")

                def format_time_local(ts):
                    if not ts:
                        return "N/A"
                    return time.strftime("%I:%M:%S %p", time.localtime(ts / 1000.0))

                def add_meta_item(parent, r, c, label, value):
                    item_frame = tk.Frame(parent, bg="#0f172a")
                    item_frame.grid(row=r, column=c, sticky="w", pady=2, padx=(0, 8))
                    
                    key_lbl = tk.Label(
                        item_frame,
                        text=f"{label}: ",
                        font=("Segoe UI", 9),
                        fg=self.text_muted,
                        bg="#0f172a"
                    )
                    key_lbl.pack(side="left")
                    
                    val_lbl = tk.Label(
                        item_frame,
                        text=str(value),
                        font=("Segoe UI", 9, "bold"),
                        fg=self.text_light,
                        bg="#0f172a"
                    )
                    val_lbl.pack(side="left")

                add_meta_item(stats_grid, 0, 0, "Appearances", alert.get('appearance_count', 1))
                add_meta_item(stats_grid, 0, 1, "Duration", dur_str)
                add_meta_item(stats_grid, 1, 0, "First Seen", format_time_local(first_seen))
                add_meta_item(stats_grid, 1, 1, "Last Seen", format_time_local(last_seen))

                # Check for individual alert video path
                alert_video_rel_path = alert.get("video_path")
                has_alert_video = False
                full_alert_video_path = None
                if alert_video_rel_path:
                    full_alert_video_path = Path(__file__).resolve().parent / alert_video_rel_path
                    if full_alert_video_path.exists():
                        has_alert_video = True

                if has_alert_video:
                    btn_row = tk.Frame(info_col, bg="#0f172a")
                    btn_row.pack(fill="x", anchor="w", pady=(8, 0))
                    
                    alert_player_container = tk.Frame(det_card, bg="#0f172a")
                    
                    def make_toggle_alert_video(path=full_alert_video_path, btn_widget=None, container=alert_player_container):
                        def toggle():
                            if container.winfo_children():
                                # Close player
                                for w in container.winfo_children():
                                    w.destroy()
                                container.grid_forget()
                                btn_widget.configure(text="▶ Watch Evidence", bg="#334155")
                                if hasattr(self, 'active_video_player') and self.active_video_player:
                                    try:
                                        self.active_video_player.destroy_player()
                                    except Exception:
                                        pass
                                    self.active_video_player = None
                            else:
                                # Open player
                                if hasattr(self, 'active_video_player') and self.active_video_player:
                                    try:
                                        self.active_video_player.destroy_player()
                                    except Exception:
                                        pass
                                    self.active_video_player = None
                                
                                container.grid(row=1, column=0, columnspan=2, padx=12, pady=(0, 12), sticky="ew")
                                
                                player = EmbeddedVideoPlayer(
                                    container, 
                                    str(path), 
                                    bg_color="#0f172a", 
                                    border_color=self.border_color,
                                    text_light=self.text_light,
                                    text_muted=self.text_muted,
                                    width=320,
                                    height=240
                                )
                                player.pack(fill="x")
                                self.active_video_player = player
                                btn_widget.configure(text="✕ Close Evidence", bg=self.danger_color)
                                
                                # Override player's close button to use this toggle function
                                player.close_btn.configure(command=toggle)
                        return toggle
                        
                    play_alert_btn = tk.Button(
                        btn_row,
                        text="▶ Watch Evidence",
                        font=("Segoe UI", 8, "bold"),
                        fg=self.text_light,
                        bg="#334155",
                        activeforeground=self.text_light,
                        activebackground="#475569",
                        bd=0,
                        cursor="hand2",
                        padx=8,
                        pady=3
                    )
                    play_alert_btn.pack(side="left")
                    play_alert_btn.configure(command=make_toggle_alert_video(full_alert_video_path, play_alert_btn, alert_player_container))

    def show_recordings_page(self):
        self.clear_temp_image()
        self.clear_container()
        self.root.geometry("1920x1080")

        # Split layout configuration
        self.main_container.columnconfigure(0, weight=1, uniform="recordings_layout")
        self.main_container.columnconfigure(1, weight=1, uniform="recordings_layout")
        self.main_container.rowconfigure(0, weight=1)

        # Left Column: Recordings List
        left_pane = tk.Frame(self.main_container, bg=self.bg_color)
        left_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 15))

        # Create a header row in left pane for title and Delete All button
        title_row = tk.Frame(left_pane, bg=self.bg_color)
        title_row.pack(fill="x", pady=(0, 20))

        title_lbl = tk.Label(
            title_row,
            text="Surveillance Recordings",
            font=("Segoe UI", 20, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        title_lbl.pack(side="left", anchor="w")

        del_all_btn = tk.Button(
            title_row,
            text="Delete All",
            font=("Segoe UI", 9, "bold"),
            fg="#f8fafc",
            bg="#ef4444",
            activeforeground="#f8fafc",
            activebackground="#dc2626",
            bd=0,
            cursor="hand2",
            padx=10,
            pady=4,
            command=self.delete_all_recordings
        )
        del_all_btn.pack(side="right", padx=(10, 0))

        list_card = tk.Frame(left_pane, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        list_card.pack(fill="both", expand=True)

        # Setup scrollable frame
        canvas = tk.Canvas(list_card, bg=self.panel_color, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_card, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=self.panel_color)
        
        def _configure_canvas(event):
            canvas.itemconfig(canvas_window, width=event.width)
        canvas.bind("<Configure>", _configure_canvas)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side="right", fill="y", pady=10)

        # Enable mouse scroll when hover
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        # Right Column: Video Playback & Details Card
        self.right_pane = tk.Frame(self.main_container, bg=self.bg_color)
        self.right_pane.grid(row=0, column=1, sticky="nsew", padx=(15, 0))

        detail_title = tk.Label(
            self.right_pane,
            text="Video Player & Details",
            font=("Segoe UI", 24, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        detail_title.pack(anchor="w", pady=(0, 20))

        self.recording_detail_card = tk.Frame(self.right_pane, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        self.recording_detail_card.pack(fill="both", expand=True)

        self.empty_recording_lbl = tk.Label(
            self.recording_detail_card,
            text="Select a surveillance recording from the list on the left to play the video feed.",
            font=("Segoe UI", 12, "italic"),
            fg=self.text_muted,
            bg=self.panel_color,
            wraplength=350
        )
        self.empty_recording_lbl.pack(expand=True, pady=40)

        # Load sessions from JSON to check for video paths
        sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
        sessions = []
        if sessions_path.exists():
            try:
                sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
            except Exception:
                sessions = []

        # Back to Dashboard button at bottom of Left Pane
        back_btn = tk.Button(
            left_pane,
            text="Back to Dashboard",
            font=("Segoe UI", 12, "bold"),
            fg=self.text_light,
            bg="#475569",
            activeforeground=self.text_light,
            activebackground="#334155",
            bd=0,
            cursor="hand2",
            padx=20,
            pady=10,
            command=self.show_dashboard_page
        )
        back_btn.pack(fill="x", pady=(15, 0))

        # Filter sessions that have valid video path on disk
        valid_recordings = []
        alerts_path = Path(detect.LOCAL_ALERTS_FILE)
        all_alerts = []
        if alerts_path.exists():
            try:
                all_alerts = json.loads(alerts_path.read_text(encoding="utf-8") or "[]")
            except Exception:
                pass

        for s in sessions:
            video_rel_path = s.get("video_path")
            if video_rel_path:
                full_video_path = Path(__file__).resolve().parent / video_rel_path
                if full_video_path.exists():
                    # Calculate duration and timestamps
                    summary = self.summarize_session_locally(s, all_alerts)
                    valid_recordings.append({
                        "session": s,
                        "video_path": full_video_path,
                        "summary": summary
                    })

        if not valid_recordings:
            empty_lbl = tk.Label(
                scrollable_frame,
                text="No recorded session videos found.",
                font=("Segoe UI", 11, "italic"),
                fg=self.text_muted,
                bg=self.panel_color
            )
            empty_lbl.pack(pady=40, fill="x")
        else:
            for idx, rec in enumerate(valid_recordings):
                s = rec["session"]
                summary = rec["summary"]
                
                row_frame = tk.Frame(scrollable_frame, bg=self.panel_color, cursor="hand2")
                row_frame.pack(fill="x", pady=2)
                
                def select_handler(e, r=rec):
                    self.display_recording_detail(r)

                row_frame.bind("<Button-1>", select_handler)

                # Pack delete button first on the right side
                del_btn = tk.Label(
                    row_frame,
                    text="🗑",
                    font=("Segoe UI", 12),
                    fg="#ef4444",
                    bg=self.panel_color,
                    cursor="hand2"
                )
                del_btn.pack(side="right", padx=15, pady=10)
                del_btn.bind("<Button-1>", lambda e, s_id=s.get("session_id"): self.delete_recording(s_id))

                time_str = f"{s.get('date')} at {s.get('time')}"
                date_lbl = tk.Label(
                    row_frame,
                    text=time_str,
                    font=("Segoe UI", 11, "bold"),
                    fg=self.text_light,
                    bg=self.panel_color,
                    anchor="w",
                    cursor="hand2"
                )
                date_lbl.pack(anchor="w", padx=15, pady=(8, 2))
                date_lbl.bind("<Button-1>", select_handler)

                ms = summary.get("duration_ms") or 0
                sec = int(ms / 1000)
                dur_str = f"{sec}s" if sec < 60 else f"{sec // 60}m {sec % 60}s"
                
                stat_str = f"Duration: {dur_str} | ID: {s.get('session_id')[:8]}"
                desc_lbl = tk.Label(
                    row_frame,
                    text=stat_str,
                    font=("Segoe UI", 9),
                    fg=self.text_muted,
                    bg=self.panel_color,
                    anchor="w",
                    cursor="hand2"
                )
                desc_lbl.pack(anchor="w", padx=15, pady=(0, 8))
                desc_lbl.bind("<Button-1>", select_handler)

                if idx < len(valid_recordings) - 1:
                    sep = tk.Frame(scrollable_frame, bg=self.border_color, height=1)
                    sep.pack(fill="x", padx=10, pady=2)

    def display_recording_detail(self, rec):
        for widget in self.recording_detail_card.winfo_children():
            widget.destroy()

        # Stop any other active video player
        if hasattr(self, 'active_video_player') and self.active_video_player:
            try:
                self.active_video_player.destroy_player()
            except Exception:
                pass
            self.active_video_player = None

        s = rec["session"]
        summary = rec["summary"]
        video_path = rec["video_path"]

        # Card container with vertical scrollbar if details overflow
        canvas = tk.Canvas(self.recording_detail_card, bg=self.panel_color, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.recording_detail_card, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=self.panel_color)
        
        def _configure_canvas(event):
            canvas.itemconfig(canvas_window, width=event.width)
        canvas.bind("<Configure>", _configure_canvas)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side="right", fill="y", pady=10)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        # Video Player Frame (unfolded immediately!)
        player_frame = tk.Frame(scrollable_frame, bg="#0f172a", highlightbackground=self.border_color, highlightthickness=1)
        player_frame.pack(fill="x", padx=15, pady=(10, 15))

        player = EmbeddedVideoPlayer(
            player_frame, 
            str(video_path), 
            bg_color="#0f172a", 
            border_color=self.border_color,
            text_light=self.text_light,
            text_muted=self.text_muted,
            width=380,
            height=280,
            scores_timeline=s.get("scores_timeline", [])
        )
        player.pack(fill="both", expand=True)
        self.active_video_player = player
        
        # Hide close button inside player since it's already integrated in details panel
        player.close_btn.pack_forget()

        # Metadata Card (basic details)
        meta_card = tk.Frame(scrollable_frame, bg="#0f172a", highlightbackground=self.border_color, highlightthickness=1)
        meta_card.pack(fill="x", padx=15, pady=(0, 15))

        details_title = tk.Label(
            meta_card,
            text="RECORDING DETAILS",
            font=("Segoe UI", 9, "bold"),
            fg="#38bdf8",
            bg="#0f172a"
        )
        details_title.pack(anchor="w", padx=15, pady=(12, 6))

        # Calculate started at and ended at dates
        started_ms = s.get("started_at")
        duration_ms = summary.get("duration_ms") or 0
        ended_ms = started_ms + duration_ms if started_ms else None

        def fmt_time_local(ms):
            if not ms:
                return "N/A"
            return time.strftime("%I:%M:%S %p", time.localtime(ms / 1000.0))

        def add_detail_row(label, val):
            row = tk.Frame(meta_card, bg="#0f172a")
            row.pack(fill="x", padx=15, pady=4)
            
            lbl_widget = tk.Label(row, text=f"{label}:", font=("Segoe UI", 10), fg=self.text_muted, bg="#0f172a")
            lbl_widget.pack(side="left")
            
            val_widget = tk.Label(row, text=str(val), font=("Segoe UI", 10, "bold"), fg=self.text_light, bg="#0f172a")
            val_widget.pack(side="right")

        ms = summary.get("duration_ms") or 0
        sec = int(ms / 1000)
        dur_str = f"{sec}s" if sec < 60 else f"{sec // 60}m {sec % 60}s"

        add_detail_row("Session Date", s.get("date"))
        add_detail_row("Recorded From", fmt_time_local(started_ms))
        add_detail_row("Recorded Until", fmt_time_local(ended_ms))
        add_detail_row("Total Duration", dur_str)
        add_detail_row("Session Identifier", s.get("session_id"))
        add_detail_row("File Location", Path(video_path).name)

        # Add red Delete Video Recording button in detailed view
        del_frame = tk.Frame(scrollable_frame, bg=self.panel_color)
        del_frame.pack(fill="x", padx=15, pady=(10, 15))
        
        del_btn = tk.Button(
            del_frame,
            text="Delete Video Recording",
            font=("Segoe UI", 11, "bold"),
            fg="#f8fafc",
            bg="#ef4444",
            activeforeground="#f8fafc",
            activebackground="#dc2626",
            bd=0,
            cursor="hand2",
            padx=15,
            pady=8,
            command=lambda: self.delete_recording(s.get("session_id"))
        )
        del_btn.pack(fill="x")

    def delete_all_sessions(self):
        confirm = messagebox.askyesno("Delete All Sessions", "Are you sure you want to delete ALL sessions, alerts, screenshots, and video files? This cannot be undone.")
        if not confirm:
            return
        try:
            sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
            alerts_path = Path(detect.LOCAL_ALERTS_FILE)
            sessions = []
            alerts = []
            if sessions_path.exists():
                try:
                    sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
                except Exception:
                    pass
            if alerts_path.exists():
                try:
                    alerts = json.loads(alerts_path.read_text(encoding="utf-8") or "[]")
                except Exception:
                    pass
            # Delete all video files
            for s in sessions:
                video_rel = s.get("video_path")
                if video_rel:
                    p = Path(__file__).resolve().parent / video_rel
                    if p.exists():
                        try:
                            p.unlink()
                        except Exception:
                            pass
            # Delete all alert screenshots and clips
            for a in alerts:
                for field in ("screenshot_path", "video_path"):
                    rel = a.get(field)
                    if rel:
                        p = Path(__file__).resolve().parent / rel
                        if p.exists():
                            try:
                                p.unlink()
                            except Exception:
                                pass
            sessions_path.write_text("[]", encoding="utf-8")
            alerts_path.write_text("[]", encoding="utf-8")
            messagebox.showinfo("Done", "All sessions and associated data have been deleted.")
            self.show_sessions_page()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete all sessions: {e}")

    def delete_all_recordings(self):
        confirm = messagebox.askyesno("Delete All Recordings", "Are you sure you want to delete ALL video recording files? Session analytics will be preserved.")
        if not confirm:
            return
        try:
            sessions_path = Path(detect.LOCAL_SESSIONS_FILE)
            sessions = []
            if sessions_path.exists():
                try:
                    sessions = json.loads(sessions_path.read_text(encoding="utf-8") or "[]")
                except Exception:
                    pass
            for s in sessions:
                video_rel = s.get("video_path")
                if video_rel:
                    p = Path(__file__).resolve().parent / video_rel
                    if p.exists():
                        try:
                            p.unlink()
                        except Exception:
                            pass
                    s["video_path"] = ""
            sessions_path.write_text(json.dumps(sessions, indent=2, ensure_ascii=False), encoding="utf-8")
            messagebox.showinfo("Done", "All video recording files have been deleted.")
            self.show_recordings_page()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete all recordings: {e}")

    def show_screenshots_page(self):
        self.clear_temp_image()
        self.clear_container()
        self.root.geometry("1920x1080")

        self.main_container.columnconfigure(0, weight=1)
        self.main_container.rowconfigure(0, weight=1)

        page_frame = tk.Frame(self.main_container, bg=self.bg_color)
        page_frame.grid(row=0, column=0, sticky="nsew")
        page_frame.columnconfigure(0, weight=1)
        page_frame.rowconfigure(1, weight=1)

        # Header row
        header_row = tk.Frame(page_frame, bg=self.bg_color)
        header_row.grid(row=0, column=0, sticky="ew", pady=(0, 20))

        title_lbl = tk.Label(
            header_row,
            text="Threat Screenshots",
            font=("Segoe UI", 24, "bold"),
            fg=self.text_light,
            bg=self.bg_color
        )
        title_lbl.pack(side="left", anchor="w")

        btn_row = tk.Frame(header_row, bg=self.bg_color)
        btn_row.pack(side="right")

        del_all_btn = tk.Button(
            btn_row,
            text="🗑 Delete All Screenshots",
            font=("Segoe UI", 10, "bold"),
            fg="#f8fafc",
            bg="#ef4444",
            activeforeground="#f8fafc",
            activebackground="#dc2626",
            bd=0,
            cursor="hand2",
            padx=12,
            pady=6,
            command=self._delete_all_screenshots
        )
        del_all_btn.pack(side="right", padx=(8, 0))

        back_btn = tk.Button(
            btn_row,
            text="← Dashboard",
            font=("Segoe UI", 10, "bold"),
            fg=self.text_light,
            bg="#475569",
            activeforeground=self.text_light,
            activebackground="#334155",
            bd=0,
            cursor="hand2",
            padx=12,
            pady=6,
            command=self.show_dashboard_page
        )
        back_btn.pack(side="right")

        # Scrollable grid area
        grid_card = tk.Frame(page_frame, bg=self.panel_color, highlightbackground=self.border_color, highlightthickness=1)
        grid_card.grid(row=1, column=0, sticky="nsew")

        canvas = tk.Canvas(grid_card, bg=self.panel_color, highlightthickness=0)
        scrollbar = ttk.Scrollbar(grid_card, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=self.panel_color)

        def _configure_canvas(event):
            canvas.itemconfig(canvas_window, width=event.width)
        canvas.bind("<Configure>", _configure_canvas)
        scrollable_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side="right", fill="y", pady=10)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        # Gather all screenshot files from snapshots dir
        snapshot_dir = Path(detect.SNAPSHOT_DIR)
        screenshot_files = sorted(snapshot_dir.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True) if snapshot_dir.exists() else []

        if not screenshot_files:
            empty_lbl = tk.Label(
                scrollable_frame,
                text="No threat screenshots found.\nScreenshots are captured automatically when the threat score reaches 3 or above.",
                font=("Segoe UI", 12, "italic"),
                fg=self.text_muted,
                bg=self.panel_color,
                justify="center"
            )
            empty_lbl.pack(expand=True, pady=60)
        else:
            # Grid layout: 3 columns
            COLS = 3
            THUMB_SIZE = 180

            if not hasattr(self, '_screenshot_thumbnails'):
                self._screenshot_thumbnails = []
            self._screenshot_thumbnails.clear()

            count_lbl = tk.Label(
                scrollable_frame,
                text=f"{len(screenshot_files)} screenshot(s) found",
                font=("Segoe UI", 10),
                fg=self.text_muted,
                bg=self.panel_color
            )
            count_lbl.pack(anchor="w", padx=15, pady=(10, 8))

            grid_frame = tk.Frame(scrollable_frame, bg=self.panel_color)
            grid_frame.pack(fill="x", padx=15, pady=(0, 15))

            for col in range(COLS):
                grid_frame.columnconfigure(col, weight=1)

            for idx, img_path in enumerate(screenshot_files):
                row = idx // COLS
                col = idx % COLS

                cell = tk.Frame(grid_frame, bg="#0f172a", highlightbackground=self.border_color, highlightthickness=1)
                cell.grid(row=row, column=col, padx=6, pady=6, sticky="nsew")

                # Load thumbnail
                tk_img = None
                try:
                    pil_img = Image.open(img_path).resize((THUMB_SIZE, int(THUMB_SIZE * 0.56)), Image.Resampling.LANCZOS)
                    tk_img = ImageTk.PhotoImage(pil_img)
                    self._screenshot_thumbnails.append(tk_img)
                except Exception:
                    pass

                img_lbl = tk.Label(cell, bg="#0f172a")
                img_lbl.pack(fill="x", padx=4, pady=(8, 4))
                if tk_img:
                    img_lbl.configure(image=tk_img)
                else:
                    img_lbl.configure(text="No Preview", fg=self.text_muted, font=("Segoe UI", 9, "italic"), height=4)

                # Filename label
                name_lbl = tk.Label(
                    cell,
                    text=img_path.name,
                    font=("Segoe UI", 8),
                    fg=self.text_muted,
                    bg="#0f172a",
                    wraplength=THUMB_SIZE
                )
                name_lbl.pack(padx=4, pady=(0, 2))

                # Timestamp
                try:
                    mtime = img_path.stat().st_mtime
                    ts_str = time.strftime("%m/%d %I:%M %p", time.localtime(mtime))
                except Exception:
                    ts_str = ""
                ts_lbl = tk.Label(
                    cell,
                    text=ts_str,
                    font=("Segoe UI", 8),
                    fg="#64748b",
                    bg="#0f172a"
                )
                ts_lbl.pack(pady=(0, 4))

                # Delete button
                del_btn = tk.Button(
                    cell,
                    text="🗑 Delete",
                    font=("Segoe UI", 8, "bold"),
                    fg="#f8fafc",
                    bg="#ef4444",
                    activeforeground="#f8fafc",
                    activebackground="#dc2626",
                    bd=0,
                    cursor="hand2",
                    padx=8,
                    pady=4,
                    command=lambda p=img_path: self._delete_screenshot(p)
                )
                del_btn.pack(fill="x", padx=4, pady=(0, 8))

    def _delete_screenshot(self, img_path):
        confirm = messagebox.askyesno("Delete Screenshot", f"Delete screenshot:\n{img_path.name}?")
        if not confirm:
            return
        try:
            if img_path.exists():
                img_path.unlink()
            # Remove from alerts.json too
            alerts_path = Path(detect.LOCAL_ALERTS_FILE)
            if alerts_path.exists():
                try:
                    alerts = json.loads(alerts_path.read_text(encoding="utf-8") or "[]")
                    rel = detect.build_public_media_path("snapshots", img_path.name)
                    for a in alerts:
                        if a.get("screenshot_path") == rel:
                            a["screenshot_path"] = ""
                            a["screenshot_file_path"] = ""
                    alerts_path.write_text(json.dumps(alerts, indent=2, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
            self.show_screenshots_page()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete screenshot: {e}")

    def _delete_all_screenshots(self):
        confirm = messagebox.askyesno("Delete All Screenshots", "Are you sure you want to delete ALL screenshot files?")
        if not confirm:
            return
        try:
            snapshot_dir = Path(detect.SNAPSHOT_DIR)
            if snapshot_dir.exists():
                for f in snapshot_dir.glob("*.jpg"):
                    try:
                        f.unlink()
                    except Exception:
                        pass
            # Clear screenshot paths from alerts.json
            alerts_path = Path(detect.LOCAL_ALERTS_FILE)
            if alerts_path.exists():
                try:
                    alerts = json.loads(alerts_path.read_text(encoding="utf-8") or "[]")
                    for a in alerts:
                        a["screenshot_path"] = ""
                        a["screenshot_file_path"] = ""
                    alerts_path.write_text(json.dumps(alerts, indent=2, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
            messagebox.showinfo("Done", "All screenshots deleted.")
            self.show_screenshots_page()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to delete all screenshots: {e}")



    def clear_container(self):
        # Clean up any active video player widget
        if hasattr(self, 'active_video_player') and self.active_video_player:
            try:
                self.active_video_player.destroy_player()
            except Exception:
                pass
            self.active_video_player = None

        for widget in self.main_container.winfo_children():
            widget.destroy()
        # Reset weights
        self.main_container.columnconfigure(0, weight=1, uniform="")
        self.main_container.columnconfigure(1, weight=0, uniform="")
        self.main_container.rowconfigure(0, weight=1)
        self.main_container.rowconfigure(1, weight=0)

    def on_close(self):
        self.stop_detector()
        self.clear_temp_image()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = LocalSurveillanceApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
