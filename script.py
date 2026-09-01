# Code structure
from typing import Literal # noqa: I001
from collections import defaultdict

# Date stuff
from datetime import datetime, timedelta, UTC
import calendar

# Getting things downloaded
import requests
from pathlib import Path

# idk
import re

def format_text(
	text: str,
	format: Literal[
		"program_header",
		"program_text",
		"program_alt_text",
		"user_input",
		"success_message",
		"error_message",
		"default",
	] = "default",
	clear_formatting_after: bool = True
) -> str:
	"""
	Formats text using specific color and boldness settings.

	For consistency across print statements. Clears formatting after
	text (except for user inputs).
	"""
	formatted_text = ""

	match format:
		case "program_header": # Yellow bold
			formatted_text = f"\033[1;33m{text}"
		
		case "program_text": # Yellow normal
			formatted_text = f"\033[0;33m{text}"

		case "program_alt_text": # Light blue normal
			formatted_text = f"\033[0;36m{text}"
		
		case "user_input": # White bold
			formatted_text = f"\033[1;37m{text}"

		case "success_message": # Green bold
			formatted_text = f"\033[1;32m{text}"
		
		case "error_message": # Red bold
			formatted_text = f"\033[1;31m{text}"

		case _: # Default / reset (white normal)
			formatted_text = f"\033[0m{text}"

	if clear_formatting_after:
		formatted_text += "\033[0m"

	return formatted_text

def print_option(
	number: int,
	text: str,
	indent: bool = False
) -> None:
	"""
	Prints a numbered option using specific formatting.
	"""
	spacing = ""

	if indent:
		spacing = "     "
	
	print(
		spacing +
		format_text("[") +
		format_text(f"{number:02d}", "user_input") +
		format_text("]"),
		text
	)

class VideoDownloader:
	"""
	Text UI for downloading videos from a TrackMan B1 portable unit
	using the Trackman Data API credentials.
	"""
	# Setup
	def __init__(
		self,
		# Default credentials
		identifier: str = "REPLACE ME", # If substituting your credentials in, make
		client_secret: str = "REPLACE ME" # sure to put them within the "" marks
	) -> None:
		# Basics
		self.identifier = identifier
		self.client_secret = client_secret

		self.month = "current"
		self.year = "current"

		self.keep_going = True

	def print_header(self) -> None:
		"""
		Prints program name.
		"""
		print(format_text("=====================================================================", "user_input"))
		print()
		print(format_text("TrackMan Baseball B1 Portal Unit Downloader".upper(), "program_header"))
		print()
		print(format_text("=====================================================================", "user_input"))
		print()

	def print_instructions(self) -> None:
		"""
		Prints explanation on how credentials work in this program.

		Only does so if user has not modified the program's default
		credentials.
		"""
		if (self.identifier == "REPLACE ME") and (self.client_secret == "REPLACE ME"):
			print(format_text("Please provide your Trackman Data API credentials. Credentials can be", "program_text"))
			print(
				format_text("generated at:", "program_text"),
				format_text("https://teamportal.trackmanbaseball.com/dataIntegration", "program_alt_text")
			)
			print()
			print(format_text("If you do not wish to manually input your credentials each time the", "program_text"))
			print(
				format_text("program runs, change the \"", "program_text") +
				format_text("REPLACE ME", "user_input") +
				format_text("\" text inside the", "program_text"),
				format_text("identifier", "program_alt_text"),
				format_text("and", "program_text")
			)
			print(
				format_text("client_secret", "program_alt_text"),
				format_text("variables to your actual credentials. These can be", "program_text")
			)
			print(format_text("modified on lines 94 and 95 of this file.", "program_text"))
			print()

	def request_credentials(self) -> None:
		"""
		Continuously asks for credentials until they are no longer set to
		the default ("REPLACE ME") or left blank ("").
		"""
		invalid_inputs = ["REPLACE ME", ""]
		error_message = format_text("Invalid input. Please try again.\n", "error_message")
		
		while self.identifier in invalid_inputs:
			self.identifier = input(
				format_text("Identifier:", "program_text") +
				format_text(" ", "user_input", clear_formatting_after=False)
			)
				
			if self.identifier in invalid_inputs:
				print(error_message)

		print(format_text(""))

		while self.client_secret in invalid_inputs:
			self.client_secret = input(
				format_text("Client secret:", "program_text") +
				format_text(" ", "user_input", clear_formatting_after=False)
			)

			if self.client_secret in invalid_inputs:
				print(error_message)

		print(format_text(""))

	def get_access_token(self) -> None:
		"""
		Requests OAuth authentication token using previously provided credentials.
		"""
		# Request
		url = "https://login.trackman.com/connect/token"
		headers = {
			"Content-Type": "application/x-www-form-urlencoded"
		}
		data = {
			"client_id": self.identifier,
			"client_secret": self.client_secret,
			"grant_type": "client_credentials"
		}

		response = requests.post(url, headers=headers, data=data)

		# Failed request
		failures = 1
		
		while (response.status_code != 200) and failures < 5:
			print(
				format_text("Failed to authenticate using", "error_message"),
				format_text("identifier", "program_alt_text"),
				format_text(self.identifier, "user_input"),
				format_text("and", "error_message"),
				format_text("client secret", "program_alt_text"),
				format_text(self.client_secret, "user_input") +
				format_text(".", "error_message")
			)
			print()

			# Get new credentials
			self.identifier = self.client_secret = "" # Reset
			self.request_credentials() # Ask again

			# Try request again
			data = {
				"client_id": self.identifier,
				"client_secret": self.client_secret,
				"grant_type": "client_credentials"
			}

			# Try again
			response = requests.post(url, data=data)

			# Success
			if response.status_code == 200:
				break

			# More failure
			failures += 1

			# Limit fail attempts to 5
			if failures == 5:
				print(
					format_text("Failed to authenticate five times in a row. Quitting program", "error_message"),
					format_text(":(", "program_alt_text") +
					format_text(".", "error_message")
				)

				self.keep_going = False
				return

		# Successful request
		response_data = response.json()
		self.access_token = response_data["access_token"]

		print(format_text("Authentication was successful.", "success_message"))
		print()

	# Session list
	def get_sessions(self) -> None:
		"""
		Gets all sessions in a specific month/year combo.
		"""
		# Current month and year
		current_date = datetime.now()

		if self.month == "current":
			self.month = current_date.month

		if self.year == "current":
			self.year = current_date.year

		# Converted to specific date
		selected_date = datetime.strptime(f"{self.year}-{self.month}-12", "%Y-%m-%d") # 12th of month

		# For constructing date ranges
		# Done this way to prevent December/January year switch issues
		month_before = selected_date - timedelta(15)
		month_after = selected_date + timedelta(24)
		day_before = calendar.monthrange(month_before.year, month_before.month)[1] - 1 # 2nd to last day of month_before

		print(
			format_text("Retrieving practice sessions for", "program_text"),
			format_text(f"{calendar.month_name[self.month]} {self.year}", "user_input") +
			format_text("...", "program_text")
		)
		print()

		# Date ranges
		# Broken in two since requests are limited to 30 days at a time
		# Includes some of month before and after to prevent weird time
		# zone cutoff issues (since in UTC)
		date_ranges = [
			[
				datetime(month_before.year, month_before.month, day_before, 0, 0, 0, tzinfo=UTC), # From 2nd to last day of previous month
				datetime(self.year, self.month, 15, 23, 59, 59, tzinfo=UTC) # Till end of 15th of selected month
			],
			[
				datetime(self.year, self.month, 16, 0, 0, 0, tzinfo=UTC), # From 16th of selected month
				datetime(month_after.year, month_after.month, 2, 0, 0, 0, tzinfo=UTC) # Till 2nd of next month
			]
		]

		# Create new empty list or clear existing one
		self.session_list = []

		# Requests
		url = "https://dataapi.trackmanbaseball.com/api/v1/discovery/practice/sessions"
		headers = {
			"Authorization": f"Bearer {self.access_token}",
			"Accept": "text/plain",
			"Content-Type": "application/json-patch+json"
		}

		for date_range in date_ranges:
			data = {
				"sessionType": "Pitching", # This tool does not cover hitting because my organization doesn't pay for it :|
				"utcDateFrom": date_range[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
				"utcDateTo": date_range[1].strftime("%Y-%m-%dT%H:%M:%SZ")
			}

			response = requests.post(url, headers=headers, json=data)

			# Don't try to do second half if first half fails
			if response.status_code != 200:
				print(
					format_text(f"Something went wrong ({response.status_code}). Quitting program", "error_message"),
					format_text(":(", "program_alt_text") +
					format_text(".", "error_message")
				)

				self.keep_going = False
				break

			self.session_list.extend(response.json())

	def filter_sessions(self) -> None:
		"""
		Removes sessions outside of the selected month (according to
		local time).
		"""
		filtered_session_list = []

		for session in self.session_list:
			# Convert date string to datetime object
			datetime_object = datetime.strptime(session["gameDateLocal"], "%m/%d/%Y %H:%M:%S")
			
			# Make nicer string version
			pretty_time = datetime_object.strftime("%I:%M:%S %p").lstrip("0")
			
			# Save both new versions
			session["gameDateLocalObject"] = datetime_object
			session["gameDateLocalPretty"] = f"{datetime_object.month}/{datetime_object.day}/{datetime_object.year} {pretty_time}"
			
			# Only keep session if local month and year match selected
			if datetime_object.month == self.month and datetime_object.year == self.year:
				filtered_session_list.append(session)

		# Replace sessions list
		self.session_list = filtered_session_list

	def get_session_play_data(self, session: dict) -> dict:
		"""
		Gets basic play data for a session (pitcher names, pitch counts).
		"""
		session_id = session["sessionId"]

		# Request
		url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/plays/{session_id}"
		headers = {
			"Authorization": f"Bearer {self.access_token}"
		}

		response = requests.get(url, headers=headers)

		# Success
		if response.status_code == 200:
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
				name = pitch["pitcher"]["pitcher"].split(", ", 1)
				last_name = pitch["pitcher"]["last_name"] = name[0]
				display_name = pitch["pitcher"]["display_name"] = f"{name[1]} {last_name}" # First Last instead of Last, First

				# Individual play/pitch ID
				play_id = pitch["playID"]

				# Add data to organized data list
				data_by_pitcher[display_name][play_id] = {
					"play_data": pitch
				}

			for pitches in data_by_pitcher.values():
				for pitch_number, pitch in enumerate(pitches.values(), start=1):
					pitch["pitch_number"] = pitch_number
			
			session_summary = []

			# Create summary list containing last names and pitch counts
			# Would this make more sense as a dict? Probably
			for pitches in data_by_pitcher.values():
				first_pitch = next(iter(pitches.values()))
				last_name = first_pitch["play_data"]["pitcher"]["last_name"]
				session_summary.append(
					format_text(last_name, "program_alt_text") +
					f" ({len(pitches)})"
				)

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

	def prepare_session_list(self) -> None:
		"""
		Prepares session list data for print.
		"""
		# Create new empty list or clear existing one
		self.session_data = []

		# Get sessions
		self.get_sessions()

		# Handle failure
		if not self.keep_going:
			return

		# Success getting sessions
		if len(self.session_list) >= 1:
			# Clean up sessions list
			self.filter_sessions()

			# Get play data
			for session in self.session_list:
				self.session_data.append(self.get_session_play_data(session))

	def print_session_list(self) -> None:
		"""
		Prints a list containing all of the month's sessions, plus the
		pitchers that threw in each one.
		"""
		print(format_text("Sessions".upper(), "program_header"))

		# No sessions found
		if not self.session_data:
			print(format_text("No sessions found.", "error_message"))

		# Sessions found
		for session_number, session in enumerate(self.session_data, start=1):
			pitcher_list = ", ".join(pitcher for pitcher in session["session_summary"])

			print_option(
				session_number,
				"".join([
					format_text(f"{session["date_pretty"]} (", "program_text"),
					pitcher_list,
					format_text(")", "program_text")
				])
			)

		print()

	# Pitcher list
	def get_additional_session_data(
		self,
		session_id: str,
		data_type: Literal[
			"ball_data",
			"video_data"
		]
	):
		"""
		Gets pitch ball or video data.
		"""
		match data_type:
			case "ball_data":
				url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/balls/{session_id}"
				text = "ball data"

			case "video_data":
				url = f"https://dataapi.trackmanbaseball.com/api/v1/media/practice/videometadata/{session_id}"
				text = "video data"
		
		headers = {
			"Authorization": f"Bearer {self.access_token}"
		}
		
		print(
			format_text(f"Retrieving {text} for", "program_text"),
			format_text(f"{self.current_session_data["date_pretty"]}", "user_input"),
			format_text("session...", "program_text")
		)
		print()

		response = requests.get(url, headers=headers)

		# Success
		if response.status_code == 200:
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
			for pitches in self.current_session_data["data"].values():
				for play_id, data in pitches.items():
					data[data_type] = organized_data.get(play_id, default_value)

			# Update status (prevent repulling)
			self.current_session_data[f"has_{data_type}"] = True

	def print_pitcher_list(self) -> None:
		"""
		Prints a list of all pitchers that threw in a session, plus their
		pitch counts.
		"""
		print(
			format_text("Getting pitchers for", "program_text"),
			format_text(f"{self.current_session_data["date_pretty"]}", "user_input"),
			format_text("session...", "program_text")
		)
		print()

		print(format_text("Pitchers".upper(), "program_header"))

		for pitcher_number, (display_name, pitches) in enumerate(self.current_session_data["data"].items(), start=1):
			print_option(
				pitcher_number,
				"".join([
					format_text(display_name, "program_alt_text") +
					format_text(f" ({len(pitches)})")
				])
			)

		print()

	# Pitch list
	def format_pitch_info(self, pitch: dict) -> dict:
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

	def print_pitch_list(self) -> None:
		"""
		Prints list of pitches thrown by an individual pitcher, plus
		their metrics and any attached videos.
		"""
		print(
			format_text("Retrieving pitches for", "program_text"),
			format_text(f"{self.pitcher_name}", "user_input") +
			format_text("...", "program_text")
		)
		print()

		print(
			format_text(f"{self.pitcher_name}'s".upper(), "user_input"),
			format_text("Pitches".upper(), "program_header")
		)

		for pitch in self.current_pitcher_data.values():
			# Data
			video_data = pitch.get("video_data") or []

			# Values
			pitch_info = self.format_pitch_info(pitch)

			# Output
			print_option(
				pitch["pitch_number"],
				" ".join([
					format_text(f"{pitch_info["pitch_type"]}:", "program_alt_text"),
					format_text(pitch_info["velocity"]),
					format_text(pitch_info["induced_vertical_break"]),
					format_text(pitch_info["horizontal_break"]),
					format_text(pitch_info["spin_rate"])
				])
			)

			# Videos
			if video_data:
				for video_number, video in enumerate(video_data, start=1):
					print_option(
						video_number,
						format_text(video["video_name"], "program_text"),
						indent=True
					)

				additional_option_number = len(video_data) + 1

				if len(video_data) > 1:
					print_option(
						additional_option_number,
						format_text("Download all videos for this pitch", "program_text"),
						indent=True
					)

		print()

	def print_video_list(self) -> None:
		"""
		Prints list of videos of a specific pitch.
		"""
		print(format_text("Videos".upper(), "program_header"))

		for video_number, video in enumerate(self.pitch["video_data"], start=1):
			print_option(
				video_number,
				format_text(video["video_name"], "program_text")
			)
		print()
	
	# Videos
	def get_videos(self, session_id: str) -> None:
		"""
		Gets location of videos for a session.
		"""
		# Request
		url = f"https://dataapi.trackmanbaseball.com/api/v1/media/practice/videotokens/{session_id}"
		headers = {
			"Authorization": f"Bearer {self.access_token}"
		}

		response = requests.get(url, headers=headers)

		# Success
		if response.status_code == 200:
			response_data = response.json()

			urls = {}

			for credentials in response_data:
				video_type = credentials["type"]

				urls[video_type] = {
					"url": f"https://{credentials["entityPath"]}.blob.core.windows.net/{credentials["endpoint"]}/Plays/",
					"token": credentials["token"]
				}

			self.video_urls = urls
	
	def get_video_url(self, video: dict) -> str:
		"""
		Assembles the link to a video clip.
		"""
		video_type = video["cameraType"]
		url_parts = self.video_urls[f"{video_type}Videos"]

		url = f"{url_parts["url"]}{video["playId"]}/{video_type}/{video["videoClipId"]}.mov{url_parts["token"]}"

		return url

	def download_video(
		self,
		url: str,
		pitcher_name: str,
		file_name: str
	) -> None:
		"""
		Downloads video from URL.
		"""
		# Folder
		session_date = self.current_session_data["date_object"].strftime("%Y-%m-%d")
		folder_path = Path("Videos") / session_date / pitcher_name
		folder_path.mkdir(parents=True, exist_ok=True)

		# File
		file_path = folder_path / f"{file_name}.mov"

		if file_path.exists():
			print(
				format_text(file_path, "user_input"),
				format_text("already exists...", "program_text")
			)
			print()
			return

		print(
			format_text("Downloading", "program_text"),
			format_text(file_path, "user_input") +
			format_text("...", "program_text")
		)

		# Request
		with requests.get(url, stream=True) as response:
			# Success
			if response.status_code == 200:
				with file_path.open("wb") as file:
					for chunk in response.iter_content(chunk_size=8192):
						file.write(chunk)

			else:
				print(
					format_text("Failed to download", "error_message"),
					format_text(file_path, "user_input") +
					format_text(".", "error_message")
				)

	def format_file_name(
		self,
		pitch: dict,
		video: dict
	) -> str:
		"""
		Creates video file name based on pitch data.
		"""
		pitch_info = self.format_pitch_info(pitch)
		file_name = f"{pitch["pitch_number"]:02d}. {pitch_info["pitch_type"]} - {pitch_info["velocity"]} {pitch_info["induced_vertical_break"]} {pitch_info["horizontal_break"]} {pitch_info["spin_rate"]} ({video["video_name"]})"

		# Replace question marks, slashes
		cleaned_file_name = file_name.replace("???", "Unknown")
		cleaned_file_name = cleaned_file_name.replace("/", "-") # yay windows

		# Remove quotation marks
		cleaned_file_name = re.sub(r'"', "", cleaned_file_name)

		return cleaned_file_name

	def download_pitch_videos(
		self,
		pitcher_name: str,
		pitch: dict,
		video_filter: Literal[
			"iPhone",
			"Edgertronic",
		] | None = None
	) -> None:
		"""
		Downloads all* available video clips of a single pitch.

		* can filter by clip type to only download Edgertronic or
		iPhone/iPad.
		"""
		for video in pitch.get("video_data") or []:
			video_type = video.get("cameraType")

			# Filter / skip
			if video_filter is not None and video_filter != video_type:
				continue

			url = self.get_video_url(video)
			file_name = self.format_file_name(pitch, video)
			
			self.download_video(url, pitcher_name, file_name)

	def download_pitcher_videos(
		self,
		pitcher_name: str,
		pitcher_data: dict,
		video_filter: Literal[
			"iPhone",
			"Edgertronic",
		] | None = None
	) -> None:
		"""
		Downloads all* available video clips for a single pitcher.

		* can filter by clip type to only download Edgertronic or
		iPhone/iPad.
		"""
		for pitch in pitcher_data.values():
			self.download_pitch_videos(pitcher_name, pitch, video_filter)

	def download_session_videos(
		self,
		video_filter: Literal[
			"iPhone",
			"Edgertronic",
		] | None = None
	) -> None:
		"""
		Downloads all* video clips within a session.

		* can filter by clip type to only download Edgertronic or
		iPhone/iPad.
		"""
		for pitcher_name, pitcher_data in self.current_session_data["data"].items():
			self.download_pitcher_videos(pitcher_name, pitcher_data, video_filter)

	# Navigation
	def get_valid_number_input(
		self,
		max_number: int | None,
		input_text: str = "default"
	) -> int:
		"""
		Gets an integer between 1 and the provided number.
		"""
		invalid_response = True
		error_message = format_text("Invalid input. Please try again.\n", "error_message")

		if input_text == "default":
			input_text = "".join([
				format_text("Enter a number to choose an option (between ", "program_text"),
				format_text("1", "user_input"),
				format_text(" and ", "program_text"),
				format_text(max_number, "user_input"),
				format_text("): ", "program_text"),
				format_text("", "user_input", clear_formatting_after=False)
			])

		while invalid_response:
			response = input(input_text)

			# Make sure input is a number
			try:
				response = int(response)

			except: # noqa: E722
				print(error_message)
				continue

			# Success
			if max_number is not None: # noqa: SIM102
				# Nesting if statements instead of writing one for legibility
				# Make sure the number is in range
				if response < 1 or response > max_number:
					print(error_message)
					continue

			print(format_text(""))
			return response
	
	def set_session_search_range(self) -> None:
		"""
		Sets month and year for session search.
		"""
		# Get month
		self.month = self.get_valid_number_input(
			max_number=12,
			input_text="".join([
				format_text("Enter a number for the month (between ", "program_text"),
				format_text("1", "user_input"),
				format_text(" (January) and ", "program_text"),
				format_text("12", "user_input"),
				format_text(" (December)): ", "program_text"),
				format_text("", "user_input", clear_formatting_after=False)
			])
		)

		# Get year
		self.year = self.get_valid_number_input(
			max_number=None,
			input_text="".join([
				format_text("Enter a number for the year (e.g. ", "program_text"),
				format_text("2026", "user_input"),
				format_text("): ", "program_text"),
				format_text("", "user_input", clear_formatting_after=False)
			])
		)

	def print_session_menu(self) -> None:
		"""
		Prints and runs interactive menu for navigating sessions within a
		month.
		"""
		# Menu
		additional_option_number = len(self.session_data) + 1

		print(format_text("Additional Options".upper(), "program_header"))

		# Change session date
		print_option(
			additional_option_number,
			format_text("Get sessions for a different month and/or year", "program_text")
		)

		# Quit program
		print_option(
			additional_option_number + 1,
			format_text("Quit program", "error_message")
		)

		print()
		
		# Input
		response = self.get_valid_number_input(additional_option_number + 1)

		# Change month/year
		if response == additional_option_number:
			self.set_session_search_range()
			self.prepare_session_list()
			return

		# Quit
		elif response == additional_option_number + 1:
			print(format_text("Quitting...", "error_message"))
			print()

			self.use_session_list_menu = False
			return

		# Enter specific session
		self.use_pitcher_list_menu = True

		session_number = response - 1

		# For later
		self.current_session_data = self.session_data[session_number]

		data_types = ["ball_data", "video_data"]

		# Get ball and video data
		for data_type in data_types:
			if not self.current_session_data[f"has_{data_type}"]:
				self.get_additional_session_data(self.current_session_data["session_id"], data_type)

		self.get_videos(self.current_session_data["session_id"])

	def print_pitcher_menu(self) -> None:
		"""
		Prints and runs interactive menu for navigating pitchers for an
		individual session.
		"""
		# Menu
		additional_option_number = len(self.current_session_data["session_summary"]) + 1

		print(format_text("Additional Options".upper(), "program_header"))

		# Download iPhone/iPad video clips
		print_option(
			additional_option_number,
			format_text("Download all iPhone/iPad videos for this session", "program_text")
		)

		# Download Edgertronic video clips
		print_option(
			additional_option_number + 1,
			format_text("Download all Edgertronic videos for this session", "program_text")
		)

		# Download all video clips
		print_option(
			additional_option_number + 2,
			format_text("Download all videos for this session", "program_text")
		)

		# Go back to previous menu
		print_option(
			additional_option_number + 3,
			format_text("Go back to list of sessions", "program_text")
		)

		print()

		# Input
		response = self.get_valid_number_input(additional_option_number + 3)

		# Download iPhone/iPad video clips
		if response == additional_option_number:
			self.download_session_videos("iPhone")
			print()
			return

		# Download Edgertronic video clips
		elif response == additional_option_number + 1:
			self.download_session_videos("Edgertronic")
			print()
			return

		# Download all video clips
		elif response == additional_option_number + 2:
			self.download_session_videos()
			print()
			return

		# Go back to previous menu
		elif response == additional_option_number + 3:
			self.use_pitcher_list_menu = False
			return

		# Enter specific pitcher
		self.use_pitch_list_menu = True

		pitcher_number = response - 1

		# For later
		self.pitcher_name = list(self.current_session_data["data"].keys())[pitcher_number]
		self.current_pitcher_data = self.current_session_data["data"][self.pitcher_name]

	def print_pitch_menu(self) -> None:
		"""
		Prints and runs interactive menu for navigating pitches for an
		individual pitcher.
		"""
		# Menu
		additional_option_number = len(self.current_pitcher_data) + 1

		print(format_text("Additional Options".upper(), "program_header"))

		# Download iPhone/iPad video clips
		print_option(
			additional_option_number,
			format_text("Download all iPhone/iPad videos for this pitcher", "program_text")
		)

		# Download Edgertronic video clips
		print_option(
			additional_option_number + 1,
			format_text("Download all Edgertronic videos for this pitcher", "program_text")
		)

		# Download all video clips
		print_option(
			additional_option_number + 2,
			format_text("Download all videos for this pitcher", "program_text")
		)

		# Go back to previous menu
		print_option(
			additional_option_number + 3,
			format_text("Go back to list of pitchers", "program_text")
		)

		print()

		# Input
		response = self.get_valid_number_input(
			additional_option_number + 3,
			format_text("Enter a pitch number to select a video clip to download: ", "program_text")
		)

		# Download iPhone/iPad video clips
		if response == additional_option_number:
			self.download_pitcher_videos(self.pitcher_name, self.current_pitcher_data, "iPhone")
			print()
			return

		# Download Edgertronic video clips
		elif response == additional_option_number + 1:
			self.download_pitcher_videos(self.pitcher_name, self.current_pitcher_data, "Edgertronic")
			print()
			return

		# Download all video clips
		if response == additional_option_number + 2:
			self.download_pitcher_videos(self.pitcher_name, self.current_pitcher_data)
			print()
			return

		# Go back to previous menu
		elif response == additional_option_number + 3:
			self.use_pitch_list_menu = False
			return

		# Enter specific pitch
		pitch_number = response - 1
		play_id = list(self.current_pitcher_data.keys())[pitch_number]

		# For later
		self.pitch = self.current_pitcher_data[play_id]

		if not self.pitch.get("video_data"):
			print(format_text("No video available for this pitch.", "error_message"))
			print()
			return

		self.use_video_list_menu = True

	def print_video_menu(self) -> None:
		"""
		Prints and runs interactive menu for navigating individual video
		clips for a pitch.
		"""
		# Menu
		additional_option_number = len(self.pitch["video_data"]) + 1

		# Menu
		print(format_text("Additional Options".upper(), "program_header"))

		# Download iPhone/iPad video clips
		print_option(
			additional_option_number,
			format_text("Download all iPhone/iPad videos for this pitch", "program_text")
		)

		# Download Edgertronic video clips
		print_option(
			additional_option_number + 1,
			format_text("Download all Edgertronic videos for this pitch", "program_text")
		)

		# Download all video clips
		print_option(
			additional_option_number + 2,
			format_text("Download all videos for this pitch", "program_text")
		)

		# Go back to previous menu
		print_option(
			additional_option_number + 3,
			format_text("Go back to list of pitches", "program_text")
		)

		print()

		# Input
		response = self.get_valid_number_input(additional_option_number + 3)
		video_number = response - 1

		# Download iPhone/iPad video clips
		if response == additional_option_number:
			self.download_pitch_videos(self.pitcher_name, self.pitch, "iPhone")
			print()
			return

		# Download Edgertronic video clips
		elif response == additional_option_number + 1:
			self.download_pitch_videos(self.pitcher_name, self.pitch, "Edgertronic")
			print()
			return

		# Download all video clips
		elif response == additional_option_number + 2:
			self.download_pitch_videos(self.pitcher_name, self.pitch)
			print()
			return

		# Go back to previous menu
		elif response == additional_option_number + 3:
			self.use_video_list_menu = False
			return

		# Download specific video
		video = self.pitch["video_data"][video_number]
		url = self.get_video_url(video)
		file_name = self.format_file_name(self.pitch, video)

		self.download_video(url, self.pitcher_name, file_name)
		print()
		
	# Everything
	def run(self) -> None:
		"""
		Runs the entire video downloader text menu.
		"""
		# Setup - runs once at start
		self.print_header()
		self.print_instructions()
		self.request_credentials()
		self.get_access_token()

		# First quit/failure point (cannot connect)
		if not self.keep_going:
			return

		self.prepare_session_list()

		# Menu loop
		self.use_session_list_menu = True
		self.use_pitcher_list_menu = False
		self.use_pitch_list_menu = False
		self.use_video_list_menu = False

		while self.use_session_list_menu:
			self.print_session_list()
			self.print_session_menu()

			while self.use_pitcher_list_menu:
				self.print_pitcher_list()
				self.print_pitcher_menu()

				while self.use_pitch_list_menu:
					self.print_pitch_list()
					self.print_pitch_menu()

					while self.use_video_list_menu:
						self.print_video_list()
						self.print_video_menu()

vid_dl = VideoDownloader()
vid_dl.run()