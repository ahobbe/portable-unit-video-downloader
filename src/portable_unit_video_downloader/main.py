# TrackMan is iffy about capitalizing its own M and I wrote it
# however it was listed (e.g. it was lowercase on the Data API page).

# Code structure
from typing import Literal, TypedDict, Any, NotRequired # noqa: I001
import sys
from collections import defaultdict
from collections.abc import Iterator

# Credentials
import os
from dotenv import load_dotenv, set_key
import time

# Getting things
from pathlib import Path
import requests

# Date stuff
from datetime import datetime, timedelta, UTC
import calendar

# Progress bars
from tqdm import tqdm

# idk
import re

# Errors
class DataAPIError(Exception):
	"""
	Base exception for program errors.
	"""

class AuthenticationError(DataAPIError):
	"""
	Raised when OAuth token authentication fails.
	"""

class SessionDiscoveryError(DataAPIError):
	"""
	Raised when getting list of practice sessions fails.
	"""

class SessionDataError(DataAPIError):
	"""
	Raised when retrieving data for a session fails.
	"""

class VideoDownloadError(DataAPIError):
	"""
	Raised when a video is not downloaded.
	"""
	def __init__(
		self,
		error_message: str,
		file_path: Path
	) -> None:
		self.message = error_message
		self.file_path = file_path
		super().__init__(error_message)

# Types
class PitcherSummary(TypedDict):
	"""
	Data field within SessionData (session_summary).
	"""
	last_name: str
	pitch_count: int

class PitchData(TypedDict):
	"""
	Data for an individual pitch.
	"""
	play_data: dict[str, Any]
	pitch_number: int
	ball_data: NotRequired[dict[str, Any] | None]
	video_data: NotRequired[list[dict[str, Any]]]

class SessionData(TypedDict):
	"""
	Data for an individual session.
	"""
	session_id: str
	date_object: datetime
	date_pretty: str # M/D/YYYY H:MM:SS AM/PM
	session_summary: dict[str, PitcherSummary]
	has_ball_data: bool
	has_video_data: bool
	data: dict[str, dict[str, PitchData]] # Pitcher name = {play ID: pitches}

# Stuff that does things
class DataAPICredentialsManager:
	"""
	Manages credentials for working with the Trackman Data API.
	https://teamportal.trackmanbaseball.com/dataIntegration
	"""
	# .env keys
	ID_KEY = "TRACKMAN_DATA_API_IDENTIFIER"
	SECRET_KEY = "TRACKMAN_DATA_API_CLIENT_SECRET"
	ENV = ".env"

	def load_credentials(self) -> bool:
		"""
		Loads TRACKMAN_DATA_API_IDENTIFIER and
		TRACKMAN_DATA_API_CLIENT_SECRET from .env.

		Returns whether they were properly (both) loaded or not.
		"""
		# Read .env
		load_dotenv()

		# Credentials
		self.identifier = os.getenv(self.ID_KEY)
		self.client_secret = os.getenv(self.SECRET_KEY)

		return bool(self.identifier and self.client_secret)

	def save_credentials(
		self,
		identifier: str,
		client_secret: str
	) -> None:
		"""
		Saves credentials to .env as TRACKMAN_DATA_API_IDENTIFIER and
		TRACKMAN_DATA_API_CLIENT_SECRET.
		"""
		# Set
		os.environ[self.ID_KEY] = identifier
		os.environ[self.SECRET_KEY] = client_secret

		# Save
		Path(self.ENV).touch(exist_ok=True)

		set_key(self.ENV, self.ID_KEY, identifier)
		set_key(self.ENV, self.SECRET_KEY, client_secret)

class DataAPIClient:
	"""
	Interacts with the Trackman Data API to pull TrackMan B1 portable
	unit practice session (bullpen) data.

	https://support.trackmanbaseball.com/hc/en-us/articles/5089419125403-Data-Data-API-Introduction
	"""
	# Setup
	REQUEST_TIMEOUT = (15, 30)

	def get_access_token(
		self,
		identifier: str,
		client_secret: str
	) -> None:
		"""
		Requests OAuth authentication token using provided credentials.
		"""
		# Save credentials
		self._identifier = identifier
		self._client_secret = client_secret

		# Request
		url = "https://login.trackman.com/connect/token"
		headers = {
			"Content-Type": "application/x-www-form-urlencoded"
		}
		data = {
			"client_id": identifier,
			"client_secret": client_secret,
			"grant_type": "client_credentials"
		}

		# Make request
		try:
			response = requests.post(url, headers=headers, data=data, timeout=self.REQUEST_TIMEOUT)

		# Failure
		except requests.exceptions.RequestException as error:
			raise AuthenticationError("Authentication failed.") from error

		if response.status_code != 200:
			raise AuthenticationError("Authentication failed.") 

		# Success
		response_data = response.json()
		self.access_token = response_data["access_token"]

		# Start token renewal timer
		self._token_renewal_time = time.monotonic() + (55 * 60)

	def _get_auth_header(self) -> dict[str, str]:
		"""
		Refreshes Authorization header.

		Requests new token since renewal is not actually an option.
		"""
		if time.monotonic() >= self._token_renewal_time:
			self.get_access_token(self._identifier, self._client_secret)

		return {"Authorization": f"Bearer {self.access_token}"}

	# Sessions
	def _get_practice_sessions(
		self,
		start_date: datetime,
		end_date: datetime
	) -> list[dict[str, Any]]:
		"""
		Discovers pitching practice sessions within a thirty day date
		range/window.

		Does not currently work with hitting sessions.
		"""
		# Request
		url = "https://dataapi.trackmanbaseball.com/api/v1/discovery/practice/sessions"
		headers = {
			**self._get_auth_header(),
			"Accept": "text/plain",
			"Content-Type": "application/json-patch+json"
		}
		data = {
			"sessionType": "Pitching", # This tool does not cover hitting because my organization doesn't pay for it :|
			"utcDateFrom": start_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
			"utcDateTo": end_date.strftime("%Y-%m-%dT%H:%M:%SZ")
		}

		# Make request
		try:
			response = requests.post(url, headers=headers, json=data, timeout=self.REQUEST_TIMEOUT)

		# Failure
		except requests.exceptions.RequestException as error:
			raise SessionDiscoveryError("Failed to pull sessions.") from error

		if response.status_code != 200:
			raise SessionDiscoveryError("Failed to pull sessions.")

		# Success
		return response.json()
	
	@staticmethod
	def _filter_sessions(
		session_list: list[dict[str, Any]],
		date_filter: datetime
	) -> list[dict[str, Any]]:
		"""
		Removes sessions outside of the specified month (based on the
		local time, not UTC).
		"""
		filtered_session_list = []

		for session in session_list:
			# Convert date string to datetime object
			datetime_object = datetime.strptime(session["gameDateLocal"], "%m/%d/%Y %H:%M:%S")

			# Check if session is within month
			if (
				datetime_object.month != date_filter.month or
				datetime_object.year != date_filter.year
			):
				continue # Don't do anything with sessions outside of month
			
			# Use 12-hour time
			pretty_time = datetime_object.strftime("%I:%M:%S %p").lstrip("0")

			# Save both new date formats
			session["gameDateLocalObject"] = datetime_object
			session["gameDateLocalPretty"] = f"{datetime_object.month}/{datetime_object.day}/{datetime_object.year} {pretty_time}"

			filtered_session_list.append(session)

		return filtered_session_list
	
	def get_session_play_data(self, session: dict[str, Any]) -> SessionData:
		"""
		Gets basic play data for a session (pitcher names, pitch counts).
		"""
		session_id = session["sessionId"]

		# Request
		url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/plays/{session_id}"
		headers = {
			**self._get_auth_header()
		}

		# Make request
		try:
			response = requests.get(url, headers=headers, timeout=self.REQUEST_TIMEOUT)

		# Failure
		except requests.exceptions.RequestException as error:
			raise SessionDataError(f"Failed to pull play data for session on {session["gameDateLocalPretty"]}.") from error

		if response.status_code != 200:
			raise SessionDataError(f"Failed to pull play data for session on {session["gameDateLocalPretty"]}.")

		# Success
		response_data = response.json()

		# Sort data chronologically
		response_data.sort(
			key=lambda pitch: (
				pitch["taggerBehavior"]["pitchNo"] if pitch["taggerBehavior"]["pitchNo"] is not None else float("inf")
			)
		)
		
		data_by_pitcher = defaultdict(dict)

		for pitch in response_data:
			# Name cleanup
			last_name, first_name = pitch["pitcher"]["pitcher"].split(", ", 1)
			
			pitch["pitcher"]["last_name"] = last_name
			display_name = pitch["pitcher"]["display_name"] = f"{first_name} {last_name}"

			# Individual play/pitch ID
			play_id = pitch["playID"]

			# Add data to organized data
			data_by_pitcher[display_name][play_id] = {
				"play_data": pitch
			}

		# Number pitches
		for pitches in data_by_pitcher.values():
			for pitch_number, pitch in enumerate(pitches.values(), start=1):
				pitch["pitch_number"] = pitch_number

		# Create summary containing last names and pitch counts
		session_summary = {}

		for display_name, pitches in data_by_pitcher.items():
			first_pitch = next(iter(pitches.values()))

			session_summary[display_name] = {
				"last_name": first_pitch["play_data"]["pitcher"]["last_name"],
				"pitch_count": len(pitches)
			}

		session_data = {
			"session_id": session_id,
			"date_object": session["gameDateLocalObject"],
			"date_pretty": session["gameDateLocalPretty"],
			"session_summary": session_summary,
			"has_ball_data": False,
			"has_video_data": False,
			"data": data_by_pitcher
		}

		return session_data
	
	def discover_sessions_in_month(
		self,
		month: int,
		year: int
	) -> list[dict[str, Any]]:
		"""
		Gets all pitching practice sessions within a specific month.
		"""
		# Input as date
		selected_date = datetime(year, month, 12) # 12 of selected month

		# Additional date range padding
		month_before = selected_date - timedelta(days=15)
		month_after = selected_date + timedelta(days=24)
		day_before = calendar.monthrange(month_before.year, month_before.month)[1] - 1 # 2nd to last day of previous month

		# Date ranges
			# Split into two because requests are limited to 30 days (and so
			# one request cannot always cover a whole month.)

			# Includes some of month before and after to eliminate issues
			# related to local time not matching UTC time.
		dates = [
			# From 2nd to last day of previous month
			datetime(month_before.year, month_before.month, day_before, 0, 0, 0, tzinfo=UTC),
			
			# Till end of 15th of selected month / From 16th of selected month
			datetime(year, month, 16, 0, 0, 0, tzinfo=UTC),
			
			# Till 2nd of next month
			datetime(month_after.year, month_after.month, 2, 0, 0, 0, tzinfo=UTC)
		]

		# Get sessions
		sessions = []

		# First half
		sessions.extend(self._get_practice_sessions(
			start_date=dates[0],
			end_date=dates[1]
		))

		# Second half
		sessions.extend(self._get_practice_sessions(
			start_date=dates[1],
			end_date=dates[2]
		))

		# Ensure sessions are within month
		return self._filter_sessions(sessions, selected_date)

	def get_sessions_in_month(
		self,
		month: int,
		year: int
	) -> tuple[list[SessionData], list[str]]:
		"""
		Gets all sessions within a specific month, and their basic data.
		"""
		sessions = self.discover_sessions_in_month(month, year)

		# Get more thorough data for sessions
		session_data = []
		failed_sessions = []

		for session in sessions:
			try:
				session_data.append(self.get_session_play_data(session))
			
			except SessionDataError:
				failed_sessions.append(session["gameDateLocalPretty"])

		return session_data, failed_sessions

	def get_additional_session_data(
		self,
		session: SessionData,
		data_type: Literal[
			"ball_data",
			"video_data"
		]
	) -> None:
		"""
		Gets ball or video data for a session.
		"""
		session_id = session["session_id"]

		# Request
		match data_type:
			case "ball_data":
				url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/balls/{session_id}"
				text = "ball data"

			case "video_data":
				url = f"https://dataapi.trackmanbaseball.com/api/v1/media/practice/videometadata/{session_id}"
				text = "video data"
		
		headers = {
			**self._get_auth_header()
		}

		# Make request
		try:
			response = requests.get(url, headers=headers, timeout=self.REQUEST_TIMEOUT)

		# Failure
		except requests.exceptions.RequestException as error:
			raise SessionDataError(f"Failed to pull {text} for session on {session["date_pretty"]}") from error

		if response.status_code != 200:
			raise SessionDataError(f"Failed to pull {text} for session on {session["date_pretty"]}")

		# Success
		response_data = response.json()

		# Restructured data
		organized_data = {}

		match data_type:
			case "ball_data":
				for pitch in response_data:
					play_id = pitch["playId"]
					organized_data[play_id] = pitch["pitch"]

			case "video_data":
				for video in response_data:
					play_id = video["playId"]

					camera_name = video.get("cameraName") or ""
					camera_type = video.get("cameraType") or ""
					camera_target = video.get("cameraTarget") or ""

					video_name = []

					if not camera_name: # For Edgertronic videos
						video_name.append(camera_type)

					elif not camera_type: # Not sure this scenario is real
						video_name.append(camera_name)

					# Have both and they're not the same
					elif camera_name and camera_type and camera_name != camera_type:
						video_name.append(f"{camera_type} / {camera_name}")

					# Have both and they're the same
					else:
						video_name.append(camera_name)

					# Camera angle
					if camera_target:
						video_name.append(f"({camera_target})")

					video["video_name"] = " ".join(video_name)

					organized_data.setdefault(play_id, []).append(video)

		# No data
		default_value = [] if data_type == "video_data" else None

		# Added to existing data
		for pitches in session["data"].values():
			for play_id, data in pitches.items():
				data[data_type] = organized_data.get(play_id, default_value)

		# Update status (prevent repulling)
		session[f"has_{data_type}"] = True

	# Videos
	@staticmethod
	def format_pitch_info(pitch: PitchData) -> dict[str, str]:
		"""
		Formats pitch metrics in a way that handles missing fields and
		rounding.
		"""
		# Data
		play_data = pitch.get("play_data") or {}
		ball_data = pitch.get("ball_data") or {}
				
		# Values
		pitch_type = play_data.get("pitchTag", {}).get("taggedPitchType") or "Unknown"
		velo = ball_data.get("release", {}).get("relSpeed")
		ivb = ball_data.get("trajectory", {}).get("inducedVertBreak")
		hb = ball_data.get("trajectory", {}).get("horzBreak")
		spin = ball_data.get("release", {}).get("spinRate")

		# Formatted values
		velo = f"{velo:.1f}" if velo is not None else "???"
		ivb = f"{ivb:.1f}\"" if ivb is not None else "???"
		hb = f"{hb:.1f}\"" if hb is not None else "???"
		spin = f"{spin:.0f}" if spin is not None else "???"

		pitch_info = {
			"pitch_type": pitch_type,
			"velocity": f"{velo} MPH",
			"induced_vertical_break": f"{ivb} IVB",
			"horizontal_break": f"{hb} HB",
			"spin_rate": f"{spin} RPM"
		}

		return pitch_info
	
	@staticmethod
	def _format_file_name(
		pitch: PitchData,
		video: dict[str, Any]
	) -> str:
		"""
		Creates a video file name based on pitch data.
		"""
		pitch_info = DataAPIClient.format_pitch_info(pitch)
		file_name = f"{pitch["pitch_number"]:02d}. {pitch_info["pitch_type"]} - {pitch_info["velocity"]} {pitch_info["induced_vertical_break"]} {pitch_info["horizontal_break"]} {pitch_info["spin_rate"]} ({video["video_name"]})"

		# Replace question marks, slashes
		cleaned_file_name = file_name.replace("???", "Unknown")
		cleaned_file_name = cleaned_file_name.replace("/", "-") # yay windows

		# Remove quotation marks
		cleaned_file_name = re.sub(r'"', "", cleaned_file_name)

		return cleaned_file_name

	def get_video_url_parts(self, session_id: str) -> dict[str, dict[str, str]]:
		"""
		Gets base video URLs and SAS tokens for session.
		"""
		# Request
		url = f"https://dataapi.trackmanbaseball.com/api/v1/media/practice/videotokens/{session_id}"
		headers = {
			**self._get_auth_header()
		}

		# Make request
		try:
			response = requests.get(url, headers=headers, timeout=self.REQUEST_TIMEOUT)

		# Failure
		except requests.exceptions.RequestException as error:
			raise SessionDataError("Failed to get links to video clips.") from error

		if response.status_code != 200:
			raise SessionDataError("Failed to get links to video clips.")

		# Success
		response_data = response.json()

		urls = {}

		for credentials in response_data:
			video_type = credentials["type"]

			urls[video_type] = {
				"url": f"https://{credentials["entityPath"]}.blob.core.windows.net/{credentials["endpoint"]}/Plays/",
				"token": credentials["token"]
			}

		return urls

	@staticmethod
	def _get_video_url(
		video: dict[str, Any],
		video_urls: dict[str, dict[str, str]]
	) -> str:
		"""
		Assembles the link to a video clip.
		"""
		video_type = video["cameraType"]
		url_parts = video_urls[f"{video_type}Videos"]

		return f"{url_parts["url"]}{video["playId"]}/{video_type}/{video["videoClipId"]}.mov{url_parts["token"]}"

	def stream_video(
		self,
		url: str,
		session: SessionData,
		pitcher_name: str,
		file_name: str
	) -> Iterator[tuple[Path, int, int | None]]:
		"""
		Streams a video from a URL and yields the progress as it is made.
		"""
		# Folder
		session_date = session["date_object"].strftime("%Y-%m-%d")
		folder_path = Path("Videos") / session_date / pitcher_name
		folder_path.mkdir(parents=True, exist_ok=True)

		# File
		file_path = folder_path / f"{file_name}.mov"
		file_path_temp = Path(f"{file_path}.part")

		# Already downloaded
		if file_path.exists():
			raise VideoDownloadError("Video already exists. Skipping download.", file_path)

		# Request
		try:
			with requests.get(url, stream=True, timeout=self.REQUEST_TIMEOUT) as response:
				# Failure
				if response.status_code != 200:
					raise VideoDownloadError("Failed to download video.", file_path)

				# Success
				file_size = int(response.headers.get("content-length", 0)) or None

				with file_path_temp.open("wb") as file:
					yield file_path, 0, file_size

					for chunk in response.iter_content(chunk_size=8192):
						if chunk:
							file.write(chunk)
							yield file_path, len(chunk), file_size

				file_path_temp.replace(file_path)

		except (requests.exceptions.RequestException, KeyboardInterrupt) as error: # Request failed or user bailed
			file_path_temp.unlink(missing_ok=True) # Don't keep failed file

			if isinstance(error, KeyboardInterrupt): # Ctrl + C
				raise

			raise VideoDownloadError("Failed to download video.", file_path) from error

	def _prepare_pitch_video(
		self,
		session: SessionData,
		pitch: PitchData,
		video: dict[str, Any],
		video_urls: dict[str, dict[str, str]] | None = None
	) -> tuple[str, str]:
		"""
		Assembles the download URL and formats the file name for a pitch
		video.
		"""
		if video_urls is None:
			video_urls = self.get_video_url_parts(session["session_id"])

		url = self._get_video_url(video, video_urls)
		file_name = self._format_file_name(pitch, video)

		return url, file_name

	def stream_pitch_video(
		self,
		session: SessionData,
		pitcher_name: str,
		pitch: PitchData,
		video: dict[str, Any],
		video_urls: dict[str, dict[str, str]] | None = None
	) -> Iterator[tuple[Path, int, int | None]]:
		"""
		Streams a single video clip for a pitch and yields the progress
		as it is made.
		"""
		url, file_name = self._prepare_pitch_video(session, pitch, video, video_urls)

		yield from self.stream_video(url, session, pitcher_name, file_name)

	# Unused by this tool, but left for use in imports
	def download_video(
		self,
		url: str,
		session: SessionData,
		pitcher_name: str,
		file_name: str
	) -> Path:
		"""
		Downloads a video from a URL and returns the path to it.
		"""
		file_path = None

		for file_path, _, _ in self.stream_video(url, session, pitcher_name, file_name):
			pass

		return file_path

	def download_pitch_video(
		self,
		session: SessionData,
		pitcher_name: str,
		pitch: PitchData,
		video: dict[str, Any],
		video_urls: dict[str, dict[str, str]] | None = None
	) -> Path:
		"""
		Downloads a single video clip for a pitch and returns the path
		to it.
		"""
		url, file_name = self._prepare_pitch_video(session, pitch, video, video_urls)

		return self.download_video(url, session, pitcher_name, file_name)

	def download_pitch_videos(
		self,
		session: SessionData,
		pitcher_name: str,
		pitch: PitchData,
		video_filter: Literal[
			"iPhone",
			"Edgertronic",
		] | None = None,
		video_urls: dict[str, dict[str, str]] | None = None
	) -> list[Path | VideoDownloadError]:
		"""
		Downloads all* available video clips of a single pitch,
		returns the paths to them, and reports any failed download
		attempts.

		* can filter by clip type to only download Edgertronic or
		iPhone/iPad videos.
		"""
		if video_urls is None:
			video_urls = self.get_video_url_parts(session["session_id"])

		download_results = []

		for video in pitch.get("video_data") or []:
			video_type = video.get("cameraType")

			# Filter / skip mismatched camera types
			if video_filter is not None and video_filter != video_type:
				continue

			try:
				file_path = self.download_pitch_video(session, pitcher_name, pitch, video, video_urls)
				download_results.append(file_path)

			except VideoDownloadError as error:
				download_results.append(error)

		return download_results

	def download_pitcher_videos(
		self,
		session: SessionData,
		pitcher_name: str,
		pitcher_data: dict[str, PitchData],
		video_filter: Literal[
			"iPhone",
			"Edgertronic",
		] | None = None,
		video_urls: dict[str, dict[str, str]] | None = None
	) -> list[Path | VideoDownloadError]:
		"""
		Downloads all* available video clips for a single pitcher,
		returns the paths to them, and reports any failed download
		attempts.

		* can filter by clip type to only download Edgertronic or
		iPhone/iPad videos.
		"""
		if video_urls is None:
			video_urls = self.get_video_url_parts(session["session_id"])
		
		download_results = []

		for pitch in pitcher_data.values():
			download_results.extend(
				self.download_pitch_videos(session, pitcher_name, pitch, video_filter, video_urls)
			)

		return download_results

	def download_session_videos(
		self,
		session: SessionData,
		video_filter: Literal[
			"iPhone",
			"Edgertronic",
		] | None = None
	) -> list[Path | VideoDownloadError]:
		"""
		Downloads all* video clips within a session, returns the paths to
		them, and reports any failed download attempts.

		* can filter by clip type to only download Edgertronic or
		iPhone/iPad videos.
		"""
		video_urls = self.get_video_url_parts(session["session_id"])
		
		download_results = []

		for pitcher_name, pitcher_data in session["data"].items():
			download_results.extend(
				self.download_pitcher_videos(session, pitcher_name, pitcher_data, video_filter, video_urls)
			)

		return download_results

class DataAPITextInterface:
	"""
	Text interface for interacting with DataAPIClient.
	"""
	# Formatting
	@staticmethod
	def _clear_terminal() -> None:
		"""
		Clears the text in the terminal.
		"""
		os.system("cls" if os.name == "nt" else "clear")

	@staticmethod
	def _format_text(
		text: str = "",
		text_format: Literal[
			"program_header",
			"program_text",
			"program_alt_text",
			"user_input",
			"success_message",
			"error_message",
			"default"
		] = "default",
		clear_formatting_after: bool = True
	) -> str:
		"""
		Applies ANSI color/boldness formatting to text.
		"""
		TEXT_STYLES = {
			"program_header": "\033[1;33m", # Yellow / bold
			"program_text": "\033[0;33m", # Yellow / normal
			"program_alt_text": "\033[0;36m", # Light blue / normal
			"user_input": "\033[1;37m", # White / bold
			"success_message": "\033[1;32m", # Green / bold
			"error_message": "\033[1;31m", # Red / bold
			"default": "\033[0m" # White / normal / reset
		}

		formatted_text = f"{TEXT_STYLES[text_format]}{text}"

		if clear_formatting_after:
			formatted_text += TEXT_STYLES["default"]

		return formatted_text
	
	def _print_option(
		self,
		number: int,
		text: str,
		indent: bool = False
	) -> None:
		"""
		Prints a numbered option using specific formatting.
		"""
		spacing = "     " if indent else "" # 5 spaces or none
		
		print(
			spacing +
			self._format_text("[") +
			self._format_text(f"{number:02d}", "user_input") +
			self._format_text("]"),
			text
		)

	def _print_additional_options_menu(
		self,
		start_number: int,
		options: list[tuple[str, str]] # Text, format
	) -> None:
		"""
		Prints customizable Additional Options menu.
		"""
		print(self._format_text("Additional Options".upper(), "program_header"))

		for option_number, (text, text_format) in enumerate(options, start=start_number):
			self._print_option(
				option_number,
				self._format_text(text, text_format)
			)

		print()

	PROGRESS_BAR_FORMAT = "".join([
		_format_text("{desc}: ", "program_text", clear_formatting_after=False),
		_format_text("{percentage:3.0f}%", "user_input", clear_formatting_after=False),
		_format_text("|", "program_text", clear_formatting_after=False),
		"{bar}",
		_format_text("| ", "program_text", clear_formatting_after=False),
		_format_text("{n_fmt}/{total_fmt}", "user_input", clear_formatting_after=False),
		_format_text(" [{elapsed}<{remaining}, ", "program_text", clear_formatting_after=False),
		_format_text("{rate_fmt}", "user_input", clear_formatting_after=False),
		_format_text("]", "program_text")			
	])

	PITCH_PROGRESS_BAR_FORMAT = "".join([
		_format_text("{desc}: ", "program_alt_text", clear_formatting_after=False),
		_format_text("{percentage:3.0f}%", "user_input", clear_formatting_after=False),
		_format_text("|", "program_text", clear_formatting_after=False),
		"{bar}",
		_format_text("| ", "program_text", clear_formatting_after=False),
		_format_text("{n_fmt}/{total_fmt}", "user_input", clear_formatting_after=False),
		_format_text(" [{elapsed}<{remaining}, ", "program_text", clear_formatting_after=False),
		_format_text("{rate_fmt}", "user_input", clear_formatting_after=False),
		_format_text("]", "program_text")			
	])

	@staticmethod
	def _shorten_file_name(text: str, max_length: int = 42) -> str:
		"""
		Truncates text if it is beyond the set max length.
		"""
		# Short enough
		if len(text) <= max_length:
			return text

		# Shortened
		return f"{text[:max_length - 3]}..."

	# Setup
	def _print_header(self) -> None:
		"""
		Prints program name with some lines and spacing.
		"""
		print(self._format_text("=====================================================================", "user_input"))
		print()
		print(self._format_text("TrackMan Baseball B1 Portal Unit Video Downloader".upper(), "program_header"))
		print()
		print(self._format_text("=====================================================================", "user_input"))
		print()

	# Authentication
	def _prompt_credentials(self) -> tuple[str, str]:
		"""
		Asks user for their identifier and client secret.
		"""
		print(
			self._format_text("Please enter your Trackman Data API credentials. These can be found at:", "program_text"),
			self._format_text("https://teamportal.trackmanbaseball.com/dataIntegration", "program_alt_text") +
			self._format_text(".", "program_text")
		)
		print()

		identifier = input(
			self._format_text("Identifier: ", "program_text") +
			self._format_text("", "user_input", clear_formatting_after=False)
		).strip()

		client_secret = input(
			self._format_text("Client secret: ", "program_text") +
			self._format_text("", "user_input", clear_formatting_after=False)
		).strip()

		print(self._format_text())

		return identifier, client_secret
	
	def _authenticate_user(self) -> None:
		"""
		Gets valid credentials to use to request an authentication token.
		"""
		# Credentials
		credentials_manager = DataAPICredentialsManager()
		had_credentials = has_credentials = credentials_manager.load_credentials()

		if not has_credentials:
			credentials_manager.identifier, credentials_manager.client_secret = self._prompt_credentials()

		else:
			print(
				self._format_text("Using existing credentials found in", "program_text"),
				self._format_text(".env", "user_input"),
				self._format_text("file.", "program_text")
			)

		for attempt in range(3): # 3 attempts to validate
			try:
				self.api.get_access_token(
					credentials_manager.identifier,
					credentials_manager.client_secret
				)

				# Success
				print(self._format_text("Authentication was successful.", "success_message"))

				if not has_credentials:
					credentials_manager.save_credentials(
						credentials_manager.identifier,
						credentials_manager.client_secret
					)
					verb = "Updating" if had_credentials else "Saving"
					
					print(
						self._format_text(f"{verb} credentials in", "program_text"),
						self._format_text(".env", "user_input"),
						self._format_text("file.", "program_text")
					)
				
				print()
				return

			# Failure
			except AuthenticationError:
				if attempt == 2: # Really 3
					raise AuthenticationError("Failed to authenticate three times in a row. Quitting program...")

				print(self._format_text("Authentication failed. Double check your credentials, and try again.", "error_message"))
				print()
				
				has_credentials = False
				credentials_manager.identifier, credentials_manager.client_secret = self._prompt_credentials()

	# Sessions
	def _load_sessions(
		self,
		month: int,
		year: int
	) -> None:
		"""
		Loads all sessions within a specific month.
		"""
		self.current_month = f"{calendar.month_name[month]} {year}"

		print(
			self._format_text("Retrieving practice sessions for", "program_text"),
			self._format_text(self.current_month, "user_input") +
			self._format_text("...", "program_text")
		)
		print()

		try:
			session_list = self.api.discover_sessions_in_month(month, year)

			self.sessions = []
			failed_sessions = []

			for session in tqdm(
				session_list,
				desc="Loading sessions",
				unit="session",
				colour="cyan",
				bar_format=self.PROGRESS_BAR_FORMAT,
				leave=False
			):
				try:
					self.sessions.append(self.api.get_session_play_data(session))

				except SessionDataError:
					failed_sessions.append(session["gameDateLocalPretty"])

			for session in failed_sessions:
				print(
					self._format_text("Failed to retrieve data for session on", "error_message"),
					self._format_text(session, "user_input") +
					self._format_text(".", "error_message")
				)

			if failed_sessions:
				print()

		except SessionDiscoveryError:
			print(
				self._format_text("Failed to retrieve sessions for", "error_message"),
				self._format_text(self.current_month, "user_input") +
				self._format_text(".", "error_message")
			)
			print()

			self.sessions = []

	def _print_session_list(self) -> None:
		"""
		Prints a list containing all of the month's sessions, plus the
		pitchers that threw in each one.
		"""
		print(
			self._format_text(self.current_month.upper(), "user_input"),
			self._format_text("Sessions".upper(), "program_header")
		)

		# No sessions found
		if not self.sessions:
			print(self._format_text("No sessions found.", "error_message"))

		# Sessions found
		for session_number, session in enumerate(self.sessions, start=1):
			pitcher_list = []

			for details in session["session_summary"].values():
				pitcher_info = "".join(
					self._format_text(details["last_name"], "program_alt_text") +
					f" ({details["pitch_count"]})"
				)

				pitcher_list.append(pitcher_info)
			
			pitchers = ", ".join(pitcher_list)

			self._print_option(
				session_number,
				"".join([
					self._format_text(f"{session["date_pretty"]} (", "program_text"),
					pitchers,
					self._format_text(")", "program_text")
				])
			)

		print()

	# Pitchers
	def _load_pitchers(self, session: SessionData) -> bool:
		"""
		Loads pitchers, ball data, and video data for a session.
		"""
		print(
			self._format_text("Getting pitchers for", "program_text"),
			self._format_text(f"{session["date_pretty"]}", "user_input"),
			self._format_text("session...", "program_text")
		)
		print()

		data_types = ["ball_data", "video_data"]
		missing_data = []

		for data_type in data_types:
			if not session[f"has_{data_type}"]:
				missing_data.append(data_type)

		# Previously loaded
		if not missing_data:
			return True

		# Get ball and video data
		try:
			with tqdm(
				missing_data,
				desc="Loading session data",
				unit="step",
				colour="cyan",
				bar_format=self.PROGRESS_BAR_FORMAT,
				leave=False
			) as progress_bar:
				for data_type in progress_bar:
					description = "Retrieving ball data" if data_type == "ball_data" else "Retrieving video data"
					progress_bar.set_description(description)

					self.api.get_additional_session_data(session, data_type)
					
			return True

		except SessionDataError as error:
			print(self._format_text(str(error), "error_message"))
			print()
			print(self._format_text("Returning to session menu.", "program_text"))
			print()
			return False

	def _print_pitcher_list(self, session: SessionData) -> None:
		"""
		Prints a list of all pitchers that threw in a session, plus their
		pitch counts.
		"""
		print(
			self._format_text(session["date_pretty"], "user_input"),
			self._format_text("Pitchers".upper(), "program_header")
		)

		for pitcher_number, (display_name, details) in enumerate(session["session_summary"].items(), start=1):
			self._print_option(
				pitcher_number,
				" ".join([
					self._format_text(display_name, "program_alt_text"),
					self._format_text(f"({details["pitch_count"]})")
				])
			)

		print()

	# Pitches
	def _print_pitch_list(
		self,
		pitcher_name: str,
		pitcher_data: dict[str, PitchData]
	) -> None:
		"""
		Prints list of pitches thrown by an individual pitcher, plus
		their metrics and any attached videos.
		"""
		print(
			self._format_text(f"{pitcher_name}'s".upper(), "user_input"),
			self._format_text("Pitches".upper(), "program_header")
		)

		for pitch in pitcher_data.values():
			video_data = pitch.get("video_data") or []
			pitch_info = self.api.format_pitch_info(pitch)

			# Pitch
			self._print_option(
				pitch["pitch_number"],
				" ".join([
					self._format_text(f"{pitch_info["pitch_type"]}:", "program_alt_text"),
					self._format_text(pitch_info["velocity"]),
					self._format_text(pitch_info["induced_vertical_break"]),
					self._format_text(pitch_info["horizontal_break"]),
					self._format_text(pitch_info["spin_rate"])
				])
			)

			# Pitch's videos
			if video_data:
				for video_number, video in enumerate(video_data, start=1):
					self._print_option(
						video_number,
						self._format_text(video["video_name"], "program_text"),
						indent=True
					)

				# Download all of pitch's videos
				if len(video_data) > 1:
					self._print_option(
						len(video_data) + 1,
						self._format_text("Download all videos for this pitch", "program_text"),
						indent=True
					)

		print()

	# Videos
	def _print_video_list(self, pitch: PitchData) -> None:
		"""
		Prints list of videos of a specific pitch.
		"""
		print(self._format_text("Videos".upper(), "program_header"))

		for video_number, video in enumerate(pitch.get("video_data") or [], start=1):
			self._print_option(
				video_number,
				self._format_text(video["video_name"], "program_text")
			)
		
		print()

	def _print_download_results(
		self,
		results: list[Path | VideoDownloadError]
	) -> None:
		"""
		Prints success or error messages for a list of download results.
		"""
		if not results:
			print(self._format_text("No videos found matching this query.", "error_message"))
			return

		for result in results:
			# Failure
			if isinstance(result, VideoDownloadError):
				file_path = str(result.file_path)

				match result.message:
					case "Video already exists. Skipping download.":
						print(
							self._format_text(file_path, "user_input"),
							self._format_text("already exists. Skipping download.", "error_message")
						)

					case "Failed to download video.":
						print(
							self._format_text("Failed to download", "error_message"),
							self._format_text(file_path, "user_input") +
							self._format_text(".", "error_message")
						)

					case _:
						print(self._format_text(result.message, "error_message"))

			else:
				print(
					self._format_text("Downloaded", "success_message"),
					self._format_text(str(result), "user_input") +
					self._format_text(".", "success_message")
				)

	def _stream_video_with_progress(
		self,
		session: SessionData,
		pitcher_name: str,
		pitch: PitchData,
		video: dict[str, Any],
		video_urls: dict[str, dict[str, str]] | None = None,
		progress: int = 0
	) -> Path:
		"""
		Streams a video clip, displays a progress bar for it, and returns
		its file path once complete.
		"""
		# Setup
		progress_bar = None
		returned_file_path = None

		# Doing it
		try:
			for file_path, chunk_size, file_size in self.api.stream_pitch_video(session, pitcher_name, pitch, video, video_urls):
				returned_file_path = file_path

				if progress_bar is None:
					progress_bar = tqdm(
						total=file_size,
						desc=self._shorten_file_name(file_path.name),
						unit="B",
						unit_scale=True,
						unit_divisor=1024,
						colour="yellow",
						bar_format=self.PITCH_PROGRESS_BAR_FORMAT,
						position=progress,
						leave=False
					)

				progress_bar.update(chunk_size)

			return returned_file_path

		finally:
			if progress_bar is not None:
				progress_bar.close()

	def _download_video_with_progress(
		self,
		session: SessionData,
		pitcher_name: str,
		pitch: PitchData,
		video: dict[str, Any]
	) -> None:
		"""
		Downloads a video clip and prints the progress and final result.
		"""
		try:
			file_path = self._stream_video_with_progress(session, pitcher_name, pitch, video)
			self._print_download_results([file_path])
		
		except VideoDownloadError as error:
			self._print_download_results([error])

		except SessionDataError as error:
			print(self._format_text(str(error), "error_message"))

	def _prepare_videos_for_download_with_progress(
		self,
		pitcher_name: str,
		pitch: PitchData,
		video_filter: Literal[
			"iPhone",
			"Edgertronic",
		] | None = None
	) -> list[tuple[str, PitchData, dict[str, Any]]]:
		"""
		Prepares a tuple for each video being downloaded.
		"""
		videos = []
		for video in pitch.get("video_data") or []:
			# Filter / skip mismatched camera types
			if video_filter is not None and video_filter != video.get("cameraType"):
				continue

			videos.append((pitcher_name, pitch, video))

		return videos

	def _download_videos_with_progress(
		self,
		session: SessionData,
		videos: list[tuple[str, PitchData, dict[str, Any]]]
	) -> None:
		"""
		Downloads a list of videos, prints a progress bar for each video
		and for the whole batch, and the result of each download attempt.
		"""
		if not videos:
			print(self._format_text("No videos found matching this query.", "error_message"))
			return

		try:
			video_urls = self.api.get_video_url_parts(session["session_id"])

		except SessionDataError as error:
			print(self._format_text(str(error), "error_message"))
			return

		results = []

		for pitcher_name, pitch, video in tqdm(
			videos,
			desc="Overall progress",
			unit="video",
			colour="cyan",
			bar_format=self.PROGRESS_BAR_FORMAT,
			position=0,
			leave=False
		):
			try:
				file_path = self._stream_video_with_progress(session, pitcher_name, pitch, video, video_urls, progress=1)

				results.append(file_path)

			except VideoDownloadError as error:
				results.append(error)

		self._print_download_results(results)

	def _download_pitch_videos_with_progress(
		self,
		session: SessionData,
		pitcher_name: str,
		pitch: PitchData,
		filter_selection: Literal[
			"iPhone",
			"Edgertronic",
			"All"
		]
	) -> None:
		"""
		Downloads all video clips for a single pitch and prints the
		progress and result of each download attempt.
		"""
		# All fix
		video_filter = None if filter_selection == "All" else filter_selection

		videos = self._prepare_videos_for_download_with_progress(pitcher_name, pitch, video_filter)
		self._download_videos_with_progress(session, videos)

	def _download_pitcher_videos_with_progress(
		self,
		session: SessionData,
		pitcher_name: str,
		pitcher_data: dict[str, PitchData],
		filter_selection: Literal[
			"iPhone",
			"Edgertronic",
			"All"
		]
	) -> None:
		"""
		Downloads all video clips for a single pitcher and prints the
		progress and result of each download attempt.
		"""
		# All fix
		video_filter = None if filter_selection == "All" else filter_selection

		videos = []

		for pitch in pitcher_data.values():
			pitch_videos = self._prepare_videos_for_download_with_progress(pitcher_name, pitch, video_filter)
			videos.extend(pitch_videos)

		self._download_videos_with_progress(session, videos)

	def _download_session_videos_with_progress(
		self,
		session: SessionData,
		filter_selection: Literal[
			"iPhone",
			"Edgertronic",
			"All"
		]
	) -> None:
		"""
		Downloads all video clips from a session and prints the progress
		and result of each download attempt.
		"""
		# All fix
		video_filter = None if filter_selection == "All" else filter_selection

		videos = []

		for pitcher_name, pitcher_data in session["data"].items():
			for pitch in pitcher_data.values():
				pitch_videos = self._prepare_videos_for_download_with_progress(pitcher_name, pitch, video_filter)
				videos.extend(pitch_videos)

		self._download_videos_with_progress(session, videos)

	# Usage
	def _get_valid_number_input(
		self,
		max_number: int | None,
		input_text: str = "default"
	) -> int:
		"""
		Gets an integer between 1 and the provided number.
		"""
		error_message = self._format_text("Invalid input. Please try again.\n", "error_message")

		if input_text == "default":
			input_text = "".join([
				self._format_text("Enter a number to choose an option (between ", "program_text"),
				self._format_text("1", "user_input"),
				self._format_text(" and ", "program_text"),
				self._format_text(str(max_number), "user_input"),
				self._format_text("): ", "program_text"),
				self._format_text("", "user_input", clear_formatting_after=False)
			])

		while True:
			response = input(input_text)

			# Make sure input is a number
			try:
				response = int(response)

			except ValueError:
				print(error_message)
				continue

			# Success
			if max_number is not None: # noqa: SIM102
				# Nesting if statements instead of writing one for legibility
				# Make sure the number is in range
				if response < 1 or response > max_number:
					print(error_message)
					continue

			print(self._format_text(""))

			return response
	
	def _set_session_search_range(self) -> tuple[int, int]:
		"""
		Sets month and year for session search.
		"""
		# Get month
		month = self._get_valid_number_input(
			max_number=12,
			input_text="".join([
				self._format_text("Enter a number for the month (between ", "program_text"),
				self._format_text("1", "user_input"),
				self._format_text(" (January) and ", "program_text"),
				self._format_text("12", "user_input"),
				self._format_text(" (December)): ", "program_text"),
				self._format_text("", "user_input", clear_formatting_after=False)
			])
		)

		# Get year
		year = self._get_valid_number_input(
			max_number=None,
			input_text="".join([
				self._format_text("Enter a number for the year (e.g. ", "program_text"),
				self._format_text("2026", "user_input"),
				self._format_text("): ", "program_text"),
				self._format_text("", "user_input", clear_formatting_after=False)
			])
		)

		return month, year
	
	def _run_session_menu(self) -> None:
		"""
		Runs interactive menu for navigating between sessions in a month.
		"""
		# Menu
		additional_option_number = len(self.sessions) + 1
		additional_options = [
			("Get sessions for a different month and/or year", "program_text"),
			("Quit program", "error_message")
		]

		self._print_additional_options_menu(
			start_number=additional_option_number,
			options=additional_options
		)

		# Input
		response = self._get_valid_number_input(additional_option_number + len(additional_options) - 1)

		# Change month/year
		if response == additional_option_number:
			new_month, new_year = self._set_session_search_range()
			self._clear_terminal()
			self._load_sessions(new_month, new_year)
			return

		# Quit program
		elif response == additional_option_number + 1:
			print(self._format_text("Quitting...", "error_message"))
			print()

			sys.exit(0)

		# Enter specific session
		session_number = response - 1
		session = self.sessions[session_number]

		if self._load_pitchers(session):
			self._clear_terminal()
			self._run_pitcher_menu(session)
			self._clear_terminal()

	def _run_pitcher_menu(self, session: SessionData) -> None:
		"""
		Runs interactive menu for navigating between pitchers in an
		individual session.
		"""
		additional_option_number = len(session["session_summary"]) + 1
		additional_options = [
			("Download all iPhone/iPad videos for this session", "program_text"),
			("Download all Edgertronic videos for this session", "program_text"),
			("Download all videos for this session", "program_text"),
			("Go back to list of sessions", "program_text"),
			("Quit program", "error_message")
		]

		while True:
			# Menu
			self._print_pitcher_list(session)

			self._print_additional_options_menu(
				start_number=additional_option_number,
				options=additional_options
			)

			# Input
			response = self._get_valid_number_input(additional_option_number + len(additional_options) - 1)

			# Download video clips
			videos = ["iPhone", "Edgertronic", "All"]
			video_options = dict(enumerate(videos, start=additional_option_number))

			if response in video_options:
				self._download_session_videos_with_progress(session, video_options[response])
				print()
				continue

			# Go back to previous menu
			elif response == additional_option_number + 3:
				return

			# Quit program
			elif response == additional_option_number + 4:
				print(self._format_text("Quitting...", "error_message"))
				print()

				sys.exit(0)

			# Enter specific pitcher
			pitcher_number = response - 1
			pitcher_name = list(session["data"].keys())[pitcher_number]
			pitcher_data = session["data"][pitcher_name]

			self._clear_terminal()
			self._run_pitch_menu(session, pitcher_name, pitcher_data)
			self._clear_terminal()

	def _run_pitch_menu(
		self,
		session: SessionData,
		pitcher_name: str,
		pitcher_data: dict[str, PitchData]
	) -> None:
		"""
		Runs interactive menu for navigating between pitches for an
		individual pitcher.
		"""
		additional_option_number = len(pitcher_data) + 1
		additional_options = [
			("Download all iPhone/iPad videos for this pitcher", "program_text"),
			("Download all Edgertronic videos for this pitcher", "program_text"),
			("Download all videos for this pitcher", "program_text"),
			("Go back to list of pitchers", "program_text"),
			("Quit program", "error_message")
		]

		while True:
			# Menu
			self._print_pitch_list(pitcher_name, pitcher_data)

			self._print_additional_options_menu(
				start_number=additional_option_number,
				options=additional_options
			)

			# Input
			response = self._get_valid_number_input(
				additional_option_number + len(additional_options) - 1,
				self._format_text("Enter a pitch number to select a video clip to download: ", "program_text"),
				self._format_text("", "user_input", clear_formatting_after=False)
			)

			# Download video clips
			videos = ["iPhone", "Edgertronic", "All"]
			video_options = dict(enumerate(videos, start=additional_option_number))

			if response in video_options:
				self._download_pitcher_videos_with_progress(session, pitcher_name, pitcher_data, video_options[response])
				print()
				continue

			# Go back to previous menu
			elif response == additional_option_number + 3:
				return

			# Quit program
			elif response == additional_option_number + 4:
				print(self._format_text("Quitting...", "error_message"))
				print()

				sys.exit(0)

			# Enter specific pitch
			pitch_number = response - 1
			play_id = list(pitcher_data.keys())[pitch_number]
			pitch = pitcher_data[play_id]

			# Do not enter pitches without video
			if not pitch.get("video_data"):
				print(self._format_text("No video available for this pitch.", "error_message"))
				print()
				continue

			self._clear_terminal()
			self._run_video_menu(session, pitcher_name, pitch)
			self._clear_terminal()

	def _run_video_menu(
		self,
		session: SessionData,
		pitcher_name: str,
		pitch: PitchData
	) -> None:
		"""
		Runs interactive menu for navigating between video clips for a
		pitch.
		"""
		additional_option_number = len(pitch["video_data"]) + 1
		additional_options = [
			("Download all iPhone/iPad videos for this pitch", "program_text"),
			("Download all Edgertronic videos for this pitch", "program_text"),
			("Download all videos for this pitch", "program_text"),
			("Go back to list of pitches", "program_text"),
			("Quit program", "error_message")
		]

		while True:
			# Menu
			self._print_video_list(pitch)

			self._print_additional_options_menu(
				start_number=additional_option_number,
				options=additional_options
			)

			# Input
			response = self._get_valid_number_input(additional_option_number + len(additional_options) - 1)

			# Download video clips
			videos = ["iPhone", "Edgertronic", "All"]
			video_options = dict(enumerate(videos, start=additional_option_number))

			if response in video_options:
				self._download_pitch_videos_with_progress(session, pitcher_name, pitch, video_options[response])
				print()
				continue

			# Go back to previous menu
			elif response == additional_option_number + 3:
				return

			# Quit program
			elif response == additional_option_number + 4:
				print(self._format_text("Quitting...", "error_message"))
				print()

				sys.exit(0)

			# Download specific video
			video_number = response - 1
			video = pitch["video_data"][video_number]

			self._download_video_with_progress(session, pitcher_name, pitch, video)
			print()

	def run(self) -> None:
		"""
		Runs the entire text interface/menu.
		"""
		try:
			self._clear_terminal()

			# Welcome
			self._print_header()

			# Initial setup
			self.api = DataAPIClient()
			
			self._authenticate_user()

			self._clear_terminal()

			# Start with sessions from this past month
			current_date = datetime.now()

			self._load_sessions(current_date.month, current_date.year)
			
			# Start menu
			while True:
				self._print_session_list()
				self._run_session_menu()

		except AuthenticationError as error:
			print()
			print(self._format_text(str(error), "error_message"))
			print()
			sys.exit(1)

		except KeyboardInterrupt: # Ctrl + C
			print()
			print(self._format_text("Force quit initiated by user. Quitting...", "error_message"))

if __name__ == "__main__":
	vid_dl = DataAPITextInterface()
	vid_dl.run()