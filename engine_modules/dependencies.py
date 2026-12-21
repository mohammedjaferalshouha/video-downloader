"""Dependency installation, update checks, status bar, and subtitle language options."""

from .shared import *


class DependencyManagementMixin:
    # -------------------- إدارة التبعيات --------------------
    def ask_user_confirmation(self, title, message, timeout=300):
        """Publish a confirmation request to the web UI and wait for its response."""
        if self._closing:
            return False
        event = threading.Event()
        with self.dependency_prompt_lock:
            self.dependency_prompt_counter += 1
            prompt_id = self.dependency_prompt_counter
            self.dependency_prompt = {
                "id": prompt_id,
                "title": str(title),
                "message": str(message),
            }
            self._dependency_prompt_event = event
            self._dependency_prompt_result = False
        self.app_state.update({"dependency_prompt": self.dependency_prompt})
        self.log_message(f"Confirmation requested: {title}")
        if not event.wait(timeout=max(1, timeout)):
            with self.dependency_prompt_lock:
                if self.dependency_prompt and self.dependency_prompt.get("id") == prompt_id:
                    self.dependency_prompt = None
                    self._dependency_prompt_event = None
                    self.app_state.update({"dependency_prompt": None})
            return False
        with self.dependency_prompt_lock:
            result = bool(self._dependency_prompt_result)
            if self.dependency_prompt and self.dependency_prompt.get("id") == prompt_id:
                self.dependency_prompt = None
                self._dependency_prompt_event = None
                self.app_state.update({"dependency_prompt": None})
            return result

    def resolve_dependency_prompt(self, data):
        if not isinstance(data, dict):
            return {"ok": False}
        try:
            prompt_id = int(data.get("id"))
        except (TypeError, ValueError):
            return {"ok": False}
        with self.dependency_prompt_lock:
            if not self.dependency_prompt or self.dependency_prompt.get("id") != prompt_id:
                return {"ok": False, "error": "Confirmation request expired."}
            self._dependency_prompt_result = bool(data.get("accepted"))
            event = self._dependency_prompt_event
            if event:
                event.set()
        return {"ok": True}

    def ensure_dependencies(self):
        if self._closing:
            return
        def worker():
            if self._closing:
                return
            missing_required_dependencies = []
            local_yt_dlp_path = self.get_ytdlp_executable()
            if not self.is_standalone_ytdlp(local_yt_dlp_path):
                self.log_message(
                    "⚠️ Project-local standalone yt-dlp is missing or invalid; "
                    "system Python/PATH copies are not used."
                )
                if self.ask_user_confirmation(
                    "Missing dependency",
                    "The standalone yt-dlp program is missing. Download an independent copy into the project folder now?",
                ):
                    self.download_yt_dlp()
                else:
                    self.log_message("⏭️ yt-dlp download skipped by user.")
                if not self.is_standalone_ytdlp(local_yt_dlp_path):
                    missing_required_dependencies.append("yt-dlp")
            else:
                self.log_message(
                    f"✅ Project-local standalone yt-dlp found at {local_yt_dlp_path}"
                )

            ffmpeg_missing = []
            for exe in ["ffmpeg", "ffplay", "ffprobe"]:
                if not self.find_executable(exe):
                    ffmpeg_missing.append(exe)

            if ffmpeg_missing:
                self.log_message(f"⚠️ FFmpeg components missing: {', '.join(ffmpeg_missing)}.")
                if self.ask_user_confirmation(
                    "Missing dependency",
                    f"These FFmpeg components are missing: {', '.join(ffmpeg_missing)}.\n"
                    "Do you want to download them now?",
                ):
                    self.download_ffmpeg()
                else:
                    self.log_message("⏭️ FFmpeg download skipped by user.")
                if any(not self.find_executable(exe) for exe in ["ffmpeg", "ffplay", "ffprobe"]):
                    missing_required_dependencies.append("FFmpeg")
            else:
                self.log_message("✅ All FFmpeg components found (ffmpeg, ffplay, ffprobe).")

            aria2_path = self.find_executable("aria2c")
            if aria2_path:
                self.log_message(f"✅ aria2c found at {aria2_path}")
            elif self.config.get("auto_install_aria2", True):
                self.log_message("ℹ️ aria2c not found; the direct-file engine is optional.")
                if self.ask_user_confirmation(
                    "Optional download engine",
                    "aria2c is optional. Do you want to download it for direct-file transfers?",
                ):
                    if not self.download_aria2():
                        self.log_message(
                            "⚠️ aria2c is unavailable; the built-in downloader remains active."
                        )
                else:
                    self.log_message(
                        "⏭️ aria2c download skipped; the built-in downloader remains active."
                    )

            if missing_required_dependencies:
                self.set_update_status("Some features unavailable", "warning")
            else:
                self.set_update_status("Dependencies ready", "ready")
            if not self._closing and self.is_standalone_ytdlp(local_yt_dlp_path):
                self.schedule_update_check()

        threading.Thread(target=worker, daemon=True).start()

    def find_executable(self, name):
        if sys.platform == "win32" and not name.endswith(".exe"):
            name_exe = name + ".exe"
        else:
            name_exe = name
        app_executable = os.path.join(APP_DIRECTORY, name_exe)
        if name_exe.lower() in {"yt-dlp", "yt-dlp.exe"}:
            return app_executable if self.is_standalone_ytdlp(app_executable) else None
        if os.path.exists(app_executable):
            return app_executable
        return shutil.which(name_exe)

    @staticmethod
    def get_ytdlp_executable():
        """Return only the application's independent yt-dlp executable path."""
        filename = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
        return os.path.join(APP_DIRECTORY, filename)

    @staticmethod
    def is_standalone_ytdlp(path):
        """Reject absent files and tiny pip launchers; accept the official binary."""
        try:
            if not os.path.isfile(path):
                return False
            minimum_size = 1_000_000 if sys.platform == "win32" else 1
            if os.path.getsize(path) < minimum_size:
                return False
            if sys.platform == "win32":
                with open(path, "rb") as executable_file:
                    return executable_file.read(2) == b"MZ"
            return True
        except OSError:
            return False

    def create_progress_window(self, title, message):
        with self.dependency_progress_lock:
            self.dependency_progress = {
                "active": True,
                "title": str(title or "Preparing download"),
                "message": str(message or "Preparing..."),
                "percentage": None,
                "last_activity": time.monotonic(),
            }
        self.publish_dependency_status(message)
        return None, None

    def update_progress_window(self, window, progress_bar, message, value):
        percentage = int(max(0, min(100, value)))
        with self.dependency_progress_lock:
            if self.dependency_progress.get("active"):
                self.dependency_progress["message"] = str(message or "Downloading...")
                self.dependency_progress["percentage"] = percentage
                self.dependency_progress["last_activity"] = time.monotonic()
        self.publish_dependency_status(f"{message} {percentage}%")

    def publish_dependency_status(self, message):
        status_text = str(message or "Preparing download")
        self.inline_update_label = status_text
        if self.webview_hosted:
            return
        if threading.current_thread() is threading.main_thread():
            self.set_update_status(status_text, "update")
        else:
            self.window.after(0, lambda: self.set_update_status(status_text, "update"))

    def set_dependency_progress_message(self, message):
        with self.dependency_progress_lock:
            if self.dependency_progress.get("active"):
                self.dependency_progress["message"] = str(message or "Working...")
                self.dependency_progress["last_activity"] = time.monotonic()
        self.publish_dependency_status(message)

    def close_progress_window(self, window=None):
        with self.dependency_progress_lock:
            self.dependency_progress["active"] = False
            self.dependency_progress["last_activity"] = time.monotonic()
        if window is not None:
            try:
                window.grab_release()
                window.destroy()
            except Exception:
                pass

    def apply_rounded_window_corners(self, window):
        """Request rounded top-level corners on Windows 11 when the OS supports it."""
        if sys.platform != "win32":
            return

        def apply_preference():
            try:
                hwnd = wintypes.HWND(window.winfo_id())
                preference = ctypes.c_int(2)  # DWMWCP_ROUND
                dwmapi = ctypes.WinDLL("dwmapi")
                dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    33,  # DWMWA_WINDOW_CORNER_PREFERENCE
                    ctypes.byref(preference),
                    ctypes.sizeof(preference),
                )
            except Exception:
                pass

        try:
            window.after(40, apply_preference)
        except Exception:
            pass

    @staticmethod
    def _format_dependency_transfer_message(base_message, info):
        if not isinstance(info, dict):
            return str(base_message or "Downloading...")
        speed_bps = float(info.get("speed_bps") or 0.0)
        if speed_bps >= 1024 * 1024:
            speed_text = f"{speed_bps / (1024 * 1024):.1f} MB/s"
        elif speed_bps >= 1024:
            speed_text = f"{speed_bps / 1024:.0f} KB/s"
        else:
            speed_text = f"{int(speed_bps)} B/s"
        parts = [speed_text]
        conns = int(info.get("active_connections") or 0)
        if conns > 0:
            parts.append(f"{conns} conn")
        eta = info.get("eta_seconds")
        if eta is not None:
            eta_int = max(0, int(eta))
            if eta_int >= 60:
                mins, secs = divmod(eta_int, 60)
                parts.append(f"ETA {mins}m {secs:02d}s")
            else:
                parts.append(f"ETA {eta_int}s")
        return f"{base_message} ({' · '.join(parts)})"

    def download_yt_dlp(self):
        progress_window = None
        temp_dest = None
        try:
            dest = self.get_ytdlp_executable()
            temp_dest = dest + ".download"
            progress_window, progress_bar = self.create_progress_window(
                "Downloading yt-dlp", "Downloading yt-dlp..."
            )

            def update_progress(val):
                self.update_progress_window(
                    progress_window, progress_bar, "Downloading yt-dlp...", val
                )

            def update_status(info):
                msg = self._format_dependency_transfer_message("Downloading yt-dlp...", info)
                self.update_progress_window(
                    progress_window, progress_bar, msg, info.get("percentage", 0)
                )

            download_file(
                YT_DLP_URL,
                temp_dest,
                update_progress,
                cancel_check=lambda: self._closing,
                status_callback=update_status,
            )
            if not self.is_standalone_ytdlp(temp_dest):
                raise RuntimeError("The downloaded yt-dlp file is not a valid standalone executable.")
            os.replace(temp_dest, dest)
            if sys.platform != "win32":
                os.chmod(dest, 0o755)
            self.config["last_update_check"] = datetime.now().isoformat()
            self.save_config()
            self.set_update_status("yt-dlp is up to date", "ready")
            self.log_message(f"✅ Standalone yt-dlp downloaded to {dest}.")
        except DirectRangeCancelled:
            self.log_message("⏭️ yt-dlp download cancelled because the app is closing.")
        except Exception as e:
            self.log_message(f"❌ Failed to download yt-dlp: {str(e)}")
            self.notify_user(
                f"Could not download yt-dlp. Please download it manually from {YT_DLP_URL}",
                "error",
                "Dependency",
            )
        finally:
            if temp_dest and os.path.exists(temp_dest):
                try:
                    os.remove(temp_dest)
                except OSError:
                    pass
            self.close_progress_window(progress_window)

    def download_ffmpeg(self):
        progress_window = None
        try:
            if sys.platform == "win32":
                zip_path = os.path.join(tempfile.gettempdir(), "ffmpeg.zip")
                progress_window, progress_bar = self.create_progress_window(
                    "Downloading FFmpeg", "Downloading FFmpeg..."
                )

                def update_progress(val):
                    self.update_progress_window(
                        progress_window, progress_bar, "Downloading FFmpeg...", val
                    )

                def update_status(info):
                    msg = self._format_dependency_transfer_message("Downloading FFmpeg...", info)
                    self.update_progress_window(
                        progress_window, progress_bar, msg, info.get("percentage", 0)
                    )

                download_file(
                    FFMPEG_ZIP_URL,
                    zip_path,
                    update_progress,
                    cancel_check=lambda: self._closing,
                    status_callback=update_status,
                )
                self.set_dependency_progress_message("Extracting and installing FFmpeg components...")

                with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                    zip_ref.extractall(tempfile.gettempdir())
                extracted_dirs = glob.glob(os.path.join(tempfile.gettempdir(), "ffmpeg-*"))
                if not extracted_dirs:
                    raise Exception("Extraction failed: no ffmpeg-* folder found")
                extracted_dir = extracted_dirs[0]
                bin_dir = os.path.join(extracted_dir, "bin")
                if not os.path.exists(bin_dir):
                    raise Exception("bin folder not found in extracted archive")

                for exe in ["ffmpeg.exe", "ffplay.exe", "ffprobe.exe"]:
                    src = os.path.join(bin_dir, exe)
                    dst = os.path.join(APP_DIRECTORY, exe)
                    if os.path.exists(src):
                        shutil.copy(src, dst)
                        self.log_message(f"✅ Copied {exe} to application folder.")
                    else:
                        self.log_message(f"⚠️ {exe} not found in extracted archive.")

                os.remove(zip_path)
                shutil.rmtree(extracted_dir)
                self.log_message("✅ FFmpeg components installed successfully.")
            else:
                self.notify_user(
                    "Please install ffmpeg, ffplay, and ffprobe using your package manager.",
                    "info",
                    "FFmpeg required",
                )
                self.log_message("⚠️ FFmpeg not installed. Please install it manually.")
        except DirectRangeCancelled:
            self.log_message("⏭️ FFmpeg download cancelled because the app is closing.")
        except Exception as e:
            self.log_message(f"❌ Failed to download FFmpeg: {str(e)}")
            self.notify_user("Could not download FFmpeg. Please install it manually.", "error", "Dependency")
        finally:
            self.close_progress_window(progress_window)

    def download_aria2(self):
        """تثبيت aria2c الاختياري من الإصدار الرسمي مع رجوع غير معطل."""
        if sys.platform != "win32":
            self.log_message(
                "ℹ️ Install aria2c with the system package manager to enable it."
            )
            return False
        archive_path = os.path.join(tempfile.gettempdir(), "aria2-release.zip")
        progress_window, progress_bar = self.create_progress_window(
            "Installing aria2c", "Checking the official aria2 release..."
        )
        try:
            release_response = requests.get(ARIA2_GITHUB_API_LATEST, timeout=(10, 30))
            release_response.raise_for_status()
            asset = select_windows_release_asset(release_response.json())
            if not asset:
                raise RuntimeError("The official Windows aria2 archive was not found")
            asset_url = str(asset.get("browser_download_url", ""))
            if not asset_url.startswith("https://github.com/aria2/aria2/releases/"):
                raise RuntimeError("Unexpected aria2 release asset URL")
            declared_size = int(asset.get("size", 0) or 0)
            if declared_size <= 0 or declared_size > 100 * 1024 * 1024:
                raise RuntimeError("Unexpected aria2 release archive size")

            self.set_dependency_progress_message("Downloading aria2c...")
            download_file(
                asset_url,
                archive_path,
                lambda value: self.update_progress_window(
                    progress_window, progress_bar, "Downloading aria2c...", value
                ),
                timeout=60,
                cancel_check=lambda: self._closing,
                status_callback=lambda info: self.update_progress_window(
                    progress_window,
                    progress_bar,
                    self._format_dependency_transfer_message("Downloading aria2c...", info),
                    info.get("percentage", 0),
                ),
            )
            self.set_dependency_progress_message("Installing aria2c...")
            destination = os.path.join(APP_DIRECTORY, "aria2c.exe")
            with zipfile.ZipFile(archive_path, "r") as archive:
                member_name = find_aria2_member(archive.namelist())
                if not member_name:
                    raise RuntimeError("aria2c.exe is missing from the release archive")
                member_info = archive.getinfo(member_name)
                if member_info.file_size <= 0 or member_info.file_size > 50 * 1024 * 1024:
                    raise RuntimeError("Unexpected aria2c executable size")
                temporary_destination = f"{destination}.new"
                with archive.open(member_info, "r") as source:
                    with open(temporary_destination, "wb") as target:
                        shutil.copyfileobj(source, target)
                os.replace(temporary_destination, destination)
            self.log_message("✅ aria2c installed successfully.")
            return True
        except DirectRangeCancelled:
            self.log_message("⏭️ aria2c download cancelled because the app is closing.")
            return False
        except Exception as error:
            TECHNICAL_LOGGER.warning("Optional aria2 installation failed: %s", error)
            return False
        finally:
            self.close_progress_window(progress_window)
            try:
                if os.path.exists(archive_path):
                    os.remove(archive_path)
            except OSError:
                pass

    # -------------------- التحقق من التحديثات --------------------
    def schedule_update_check(self):
        last_check = self.config.get("last_update_check")
        if last_check:
            try:
                last_date = datetime.fromisoformat(last_check)
                if (datetime.now() - last_date).days >= 1:
                    self.check_for_updates(manual=False)
                else:
                    self.set_update_status("yt-dlp is up to date", "ready")
            except Exception as error:
                TECHNICAL_LOGGER.warning("Automatic update check could not read its result: %s", error)
                self.check_for_updates(manual=False)
        else:
            self.check_for_updates(manual=False)

    def check_for_updates(self, manual=True):
        self.set_update_status("Checking for updates...", "analysis")

        def worker():
            try:
                yt_dlp_path = self.find_executable("yt-dlp")
                if not yt_dlp_path:
                    self.window.after(0, lambda: self.set_update_status("yt-dlp not found", "error"))
                    if manual:
                        if self.ask_user_confirmation(
                            "Missing dependency",
                            "The standalone yt-dlp program is missing. Download an independent copy into the project folder now?",
                        ):
                            self.download_yt_dlp()
                    return

                flags = get_platform_flags()
                result = subprocess.run([yt_dlp_path, "--version"], capture_output=True, text=True, **flags)
                if result.returncode != 0:
                    raise Exception("Failed to get current version")
                current_version = result.stdout.strip().lstrip("v")

                api_response = requests.get(GITHUB_API_LATEST, timeout=10)
                if api_response.status_code != 200:
                    raise Exception("GitHub API request failed")
                latest_data = api_response.json()
                latest_version = latest_data.get("tag_name", "").strip().lstrip("v")

                if current_version == latest_version:
                    self.window.after(0, lambda: self.set_update_status("yt-dlp is up to date", "ready"))
                    if manual:
                        self.notify_user("You already have the latest version of yt-dlp.", "info", "Update")
                    self.config["last_update_check"] = datetime.now().isoformat()
                    self.save_config()
                else:
                    self.window.after(0, lambda: self.set_update_status("Update available! Click 'Update'", "update"))
                    if manual:
                        if self.ask_user_confirmation("Update Available", f"New version {latest_version} is available.\nDo you want to download it now?"):
                            self.window.after(0, self.manual_update_ytdlp)
            except Exception as e:
                self.window.after(0, lambda: self.set_update_status("Update check failed", "error"))
                if manual:
                    self.notify_user(f"Failed to check for updates: {str(e)}", "error", "Update")

        threading.Thread(target=worker, daemon=True).start()

    def manual_update_ytdlp(self):
        self.set_update_status("Updating...", "update")
        def worker():
            progress_window = None
            temp_file = None
            try:
                temp_file = self.get_ytdlp_executable() + ".update"
                progress_window, progress_bar = self.create_progress_window(
                    "Updating yt-dlp", "Downloading new version..."
                )

                def update_progress(val):
                    self.update_progress_window(
                        progress_window, progress_bar, "Downloading new version...", val
                    )

                def update_status(info):
                    msg = self._format_dependency_transfer_message("Downloading new version...", info)
                    self.update_progress_window(
                        progress_window, progress_bar, msg, info.get("percentage", 0)
                    )

                download_file(
                    YT_DLP_URL,
                    temp_file,
                    update_progress,
                    cancel_check=lambda: self._closing,
                    status_callback=update_status,
                )
                if not self.is_standalone_ytdlp(temp_file):
                    raise RuntimeError("The downloaded update is not a valid standalone executable.")
                self.set_dependency_progress_message("Installing the yt-dlp update...")

                dest = self.get_ytdlp_executable()
                os.replace(temp_file, dest)
                if sys.platform != "win32":
                    os.chmod(dest, 0o755)

                self.window.after(0, lambda: self.set_update_status("Update successful", "success"))
                self.log_message("✅ yt-dlp updated successfully.")
                self.config["last_update_check"] = datetime.now().isoformat()
                self.save_config()
                self.notify_user("yt-dlp has been updated to the latest version.", "info", "Update")
            except DirectRangeCancelled:
                self.log_message("⏭️ yt-dlp update cancelled because the app is closing.")
            except Exception as e:
                self.window.after(0, lambda: self.set_update_status("Update failed", "error"))
                self.log_message(f"❌ Update failed: {str(e)}")
                self.notify_user(f"Failed to update yt-dlp: {str(e)}", "error", "Update")
            finally:
                if temp_file and os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except OSError:
                        pass
                self.close_progress_window(progress_window)

        threading.Thread(target=worker, daemon=True).start()

    # -------------------- باقي الدوال --------------------
    def load_config(self):
        return load_configuration(
            self.config_path,
            {
                "last_download_folder": os.path.expanduser("~/Downloads"),
                "auto_install_aria2": True,
                "use_aria2_for_direct_files": True,
            },
        )

    def save_config(self):
        save_configuration(self.config_path, self.config)


    def update_action_button_layout(self, event=None):
        width = event.width if event is not None else self.buttons_frame.winfo_width()
        if width <= 1:
            return

        compact = width < 1030
        if compact == self._action_buttons_compact_layout:
            return

        self._action_buttons_compact_layout = compact
        columns = 4 if compact else len(self._action_buttons)
        for column in range(len(self._action_buttons)):
            if column < columns:
                self.buttons_frame.grid_columnconfigure(
                    column,
                    weight=1,
                    uniform="action_buttons",
                )
            else:
                self.buttons_frame.grid_columnconfigure(
                    column,
                    weight=0,
                    uniform="",
                )

        for index, button in enumerate(self._action_buttons):
            row, column = divmod(index, columns)
            button.grid(
                row=row,
                column=column,
                padx=3,
                pady=2,
                sticky="ew",
            )

    def set_status(self, text, kind="ready"):
        if hasattr(self, "clear_terminal_mirrored_direct_job"):
            self.clear_terminal_mirrored_direct_job()
        colors = {
            "ready": STATUS_READY_COLOR,
            "analysis": STATUS_ANALYSIS_COLOR,
            "download": STATUS_DOWNLOAD_COLOR,
            "update": STATUS_UPDATE_COLOR,
            "warning": STATUS_WARNING_COLOR,
            "error": STATUS_ERROR_COLOR,
            "success": STATUS_SUCCESS_COLOR,
        }
        self.status_color = colors.get(kind, STATUS_READY_COLOR)
        self.app_state.update({"status_color": self.status_color})
        self.status_bar.configure(
            text=text,
            text_color=self.status_color,
            fg_color=STATUS_SURFACES.get(kind, STATUS_SURFACE),
        )
        if hasattr(self, "pause_download_btn"):
            can_pause = self.state in {"DOWNLOADING", "PAUSED"}
            self.pause_download_btn.configure(
                state="normal" if can_pause else "disabled",
                text="Resume" if self.download_paused else "Pause",
                command=self.resume_download if self.download_paused else self.pause_download,
            )

    def notify_user(self, message, kind="info", title="Video Downloader", parent=None):
        """Show routine feedback in the app status area without opening an alert window."""
        message_text = str(message or "").strip()
        def show_inline():
            status_kind = {"info": "success", "warning": "warning", "error": "error"}.get(kind, "ready")
            summary = " ".join(message_text.split())
            self.set_status(summary[:150] or title, status_kind)
            if kind in {"warning", "error"}:
                self.log_message(f"{'⚠️' if kind == 'warning' else '❌'} {message_text}")
        self.window.after(0, show_inline)

    def set_dialog_feedback(self, label, message, kind="error"):
        if label is not None:
            try:
                if label.winfo_exists():
                    colors = {
                        "warning": STATUS_WARNING_COLOR,
                        "error": STATUS_ERROR_COLOR,
                        "success": STATUS_SUCCESS_COLOR,
                    }
                    label.configure(text=message, text_color=colors.get(kind, UI_TEXT_MUTED))
                    return
            except Exception:
                pass
        self.notify_user(message, kind, "Merge")

    def set_update_status(self, text, kind="ready"):
        colors = {
            "ready": STATUS_READY_COLOR,
            "analysis": STATUS_ANALYSIS_COLOR,
            "update": STATUS_UPDATE_COLOR,
            "warning": STATUS_WARNING_COLOR,
            "error": STATUS_ERROR_COLOR,
            "success": STATUS_SUCCESS_COLOR,
        }
        self.inline_update_label = text
        self.update_label.configure(
            text=text,
            text_color=colors.get(kind, STATUS_READY_COLOR),
            fg_color=STATUS_SURFACES.get(kind, STATUS_SURFACE),
        )

    # -------------------- قائمة اللغات والتمرير بالماوس --------------------
    def set_language_values(self, values):
        """تحديث لغات الترجمة المتاحة مع إبقاء القائمة المنسدلة صغيرة."""
        self.language_values = list(values or [])
        self.app_state.update({
            "language_options": self.language_values or ["Choose subtitle type"],
        })
        self.update_language_button()

    def get_active_subtitle_sources(self):
        """إرجاع مصادر الترجمة التي فعّلها المستخدم بالترتيب الظاهر في الواجهة."""
        sources = []
        if self.use_normal_subs_var.get():
            sources.append("normal")
        if self.use_auto_subs_var.get():
            sources.append("auto")
        return sources

    @staticmethod
    def get_subtitle_track_source(language):
        """استخراج مصدر مسار الترجمة من القيمة الداخلية للقائمة."""
        if language.endswith(" [Normal]"):
            return "normal"
        if language.endswith(" [AI]"):
            return "auto"
        return None

    @staticmethod
    def get_clean_subtitle_language(language):
        """إزالة وسم مصدر الترجمة من رمز اللغة."""
        return re.sub(r" \[(?:Normal|AI)\]$", "", language)

    def refresh_subtitle_language_options(self):
        """تصفية قائمة اللغات بحسب مصادر الترجمة التي اختارها المستخدم."""
        active_sources = set(self.get_active_subtitle_sources())
        filtered_languages = [
            language for language in self.available_sub_languages
            if self.get_subtitle_track_source(language) in active_sources
        ]
        values = ["all"] + filtered_languages if filtered_languages else []

        self.language_values = values
        if self.sub_lang_var.get() not in values:
            self.sub_lang_var.set(values[0] if values else "")

        self.lang_option.configure(state="normal" if values else "disabled")
        self.app_state.update({
            "language_options": self.language_values or ["Choose subtitle type"],
            "selected_language": self.sub_lang_var.get(),
        })
        self.update_language_button()

    def on_subtitle_source_change(self):
        """تحديث اللغات فور تغيير اختيار الترجمة العادية أو التلقائية."""
        self.refresh_subtitle_language_options()

    def update_language_button(self):
        """عرض اللغة المختارة على زر القائمة."""
        self.lang_option.configure(text=f"{self.get_language_display_name(self.sub_lang_var.get())}  ▾")

    def get_language_display_name(self, language):
        """إظهار الاسم الكامل للغة مع نوع الترجمة (AI أو Normal) بشكل منسق وأنيق."""
        if not language:
            return "Choose subtitle type"
        if language == "all":
            return "All selected subtitles"
        if language == "live_chat":
            return "Live Chat (live_chat)"
        if language == "live_chat_replay":
            return "Live Chat Replay (live_chat_replay)"

        # 1. استخراج الرمز الصافي ونوع التسمية (AI أو Normal)
        tag = ""
        clean_lang = language
        if " [Normal]" in language:
            clean_lang = language.replace(" [Normal]", "")
            tag = " [Normal]"
        elif " [AI]" in language:
            clean_lang = language.replace(" [AI]", "")
            tag = " [AI]"

        # 2. جلب الاسم الكامل من القاموس
        base_language = clean_lang.replace("_", "-").split("-", 1)[0].lower()
        language_name = LANGUAGE_NAMES.get(base_language, clean_lang)

        # 3. إرجاع الاسم الكامل الأنيق بالتركيبة المطلوبة
        return f"{language_name}{tag}"





