from typing import Literal # noqa: I001
import requests
from datetime import datetime, timedelta, UTC
import calendar
from collections import defaultdict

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
	text: str
) -> None:
	"""
	Prints a numbered option using specific formatting.
	"""
	print(
		format_text("[") +
		format_text(f"{number:02d}", "user_input") +
		format_text("]"),
		text
	)

class Video_Downloader:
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
			print(format_text("modified on lines 78 and 79 of this file.", "program_text"))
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
		selected_date = self.month_date = datetime.strptime(f"{self.year}-{self.month}-12", "%Y-%m-%d") # 12th of month

		# For constructing date ranges
		# Done this way to prevent December/January year switch issues
		month_before = selected_date - timedelta(15)
		month_after = selected_date + timedelta(24)
		day_before = calendar.monthrange(self.year, self.month)[1] - 1 # 2nd to last day of month_before

		print(
			format_text("Retrieving practice sessions for", "program_text"),
			format_text(f"{calendar.month_name[self.month]} {self.year}", "user_input") +
			format_text("...", "program_text")
		)
		print(format_text(""))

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
			if datetime_object.month == self.month_date.month and datetime_object.year == self.month_date.year:
				filtered_session_list.append(session)

		# Replace sessions list
		self.session_list = filtered_session_list

	def get_session_play_data(self, session_id: str) -> dict:
		"""
		Gets basic play data for a session (pitcher names, pitch counts).
		"""
		# Request
		url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/plays/{session_id}"
		headers = {
			"Authorization": f"Bearer {self.access_token}"
		}

		response = requests.get(url, headers=headers)

		# Success
		if response.status_code == 200:
			response_data = response.json()
			
			data_by_pitcher = defaultdict(dict)

			for pitch in response_data:
				# Name cleanup
				name = pitch["pitcher"]["pitcher"].split(", ", 1)
				last_name = pitch["pitcher"]["last_name"] = name[0]
				display_name = pitch["pitcher"]["display_name"] = f"{name[1]} {last_name}" # First Last instead of Last, First

				# Individual play/pitch ID
				play_id = pitch["playID"]

				# Add data to sorted data list
				data_by_pitcher[display_name][play_id] = {
					"play_data": pitch
				}
			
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
				"session_summary": session_summary,
				"has_ball_data": False,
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
				self.session_data.append(self.get_session_play_data(session["sessionId"]))

	def print_session_list(self) -> None:
		"""
		Prints a list containing all of the month's sessions, plus the
		pitchers that threw in each one.
		"""
		print(format_text("Sessions".upper(), "program_header"))

		# No sessions found
		if len(self.session_list) <= 1:
			print(format_text("No sessions found.", "error_message"))

		# Sessions found
		session_number = 1

		for session in self.session_list:
			pitcher_list = ", ".join(pitcher for pitcher in self.session_data[session_number - 1]["session_summary"])

			print_option(
				session_number,
				"".join([
					format_text(f"{session["gameDateLocalPretty"]} (", "program_text"),
					pitcher_list,
					format_text(")", "program_text")
				])
			)

			session_number += 1

		print(format_text(""))

	# Pitcher list
	def get_session_ball_data(self, session_id: str) -> None:
		"""
		Gets detailed, individual pitch data for a session.
		"""
		# Request
		url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/balls/{session_id}"
		headers = {
			"Authorization": f"Bearer {self.access_token}"
		}

		response = requests.get(url, headers=headers)

		# Success
		if response.status_code == 200:
			response_data = response.json()

			# Restructured data
			organized_pitches = {}

			for pitch in response_data:
				play_id = pitch["playId"]
				organized_pitches[play_id] = pitch["pitch"]

			# Added to existing data
			for pitches in self.session_data[self.session_number]["data"].values():
				for play_id, data in pitches.items():
					data["ball_data"] = organized_pitches.get(play_id)

			# Update status (prevent repulling)
			self.session_data[self.session_number]["has_ball_data"] = True

	def print_pitcher_list(self):
		pitcher_number = 1

		for display_name, pitches in self.session_data[self.session_number]["data"].items():
			print_option(
				pitcher_number,
				"".join([
					format_text(display_name, "program_alt_text") +
					format_text(f" ({len(pitches)})")
				])
			)

			pitcher_number += 1

		print()

	def get_videos(self, session_id: str) -> None:
		"""
		Get available videos for a session.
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

			print(response_data)

	# Pitch list
	def print_pitch_list(self) -> None:
		"""
		Prints list of pitches thrown by an individual pitcher.
		"""
		self.pitcher_name = list(self.session_data[self.session_number]["data"].keys())[self.pitcher_number]
		pitcher_data = self.session_data[self.session_number]["data"][self.pitcher_name]

		pitch_number = 1

		for pitch in pitcher_data.values():
			# Values
			pitch_type = pitch["play_data"].get("pitchTag", {}).get("taggedPitchType") or "Unknown"
			velo = pitch["ball_data"].get("release", {}).get("relSpeed")
			ivb = pitch["ball_data"].get("trajectory", {}).get("inducedVertBreak")
			hb = pitch["ball_data"].get("trajectory", {}).get("horzBreak")
			spin = pitch["ball_data"].get("release", {}).get("spinRate")

			# Formatted values
			velo = f"{velo:.1f}" if velo is not None else "???"
			ivb = f"{ivb:.1f}" if ivb is not None else "???"
			hb = f"{hb:.1f}" if hb is not None else "???"
			spin = f"{spin:.0f}" if spin is not None else "???"

			# Output
			print_option(
				pitch_number,
				"".join([
					format_text(pitch_type, "program_alt_text"), # Pitch type
					format_text(f" {velo} MPH / ", "program_text"), # Velocity
					format_text(f"{ivb}\" IVB / ", "program_text"), # Induced vertical break
					format_text(f"{hb}\" HB / ", "program_text"), # Horizontal break
					format_text(f"{spin} RPM", "program_text"), # Spin rate
				])
			)

			pitch_number += 1

		print()

	def download_video(self):
		pass

	# Navigation
	def get_valid_number_input(self, max_number: int | None, input_text: str = "default") -> None:
		"""
		Gets an integer between 1 and the provided number.
		"""
		invalid_response = True
		error_message = format_text("Invalid input. Please try again.\n", "error_message")

		if input_text == "default":
			input_text = "".join([
				format_text("Enter a number between ", "program_text"),
				format_text("1", "user_input"),
				format_text(" and ", "program_text"),
				format_text(max_number, "user_input"),
				format_text(": ", "program_text"),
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
				# Make sure the number is in range
				if response < 0 or response > max_number:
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
		Prints and runs interactive menu for navigating sessions.
		"""
		# Print
		additional_option_number = len(self.session_data) + 1

		print(format_text("Additional Options".upper(), "program_header"))

		# Change session date
		print_option(
			additional_option_number,
			format_text("Get sessions for a different month and/or year.", "program_text")
		)

		# Quit program
		print_option(
			additional_option_number + 1,
			format_text("Quit program.", "error_message")
		)

		print()
		
		# Input
		response = self.get_valid_number_input(additional_option_number + 1)

		if response == additional_option_number:
			self.set_session_search_range()
			self.prepare_session_list()
			return

		elif response == additional_option_number + 1:
			print(format_text("Quitting...", "program_text"))
			print()

			self.keep_going = False
			return

		# Enter specific session
		self.use_pitcher_list_menu = True
		self.session_number = response - 1

		if not self.session_data[self.session_number]["has_ball_data"]:
			self.get_session_ball_data(self.session_data[self.session_number]["session_id"])

	def print_pitcher_menu(self) -> None:
		"""
		Prints and runs interactive menu for navigating pitchers.
		"""
		# Print
		additional_option_number = len(self.session_data[self.session_number]["session_summary"]) + 1

		print(format_text("Additional Options".upper(), "program_header"))

		# Download all
		print_option(
			additional_option_number,
			format_text("Download all videos.", "program_text")
		)

		# Go back
		print_option(
			additional_option_number + 1,
			format_text("Go back to list of sessions.", "program_text")
		)

		print()

		# Input
		response = self.get_valid_number_input(additional_option_number + 1)

		if response == additional_option_number:
			return

		elif response == additional_option_number + 1:
			self.use_pitcher_list_menu = False
			return

		# Enter specific pitcher
		self.use_pitch_list_menu = True
		self.pitcher_number = response - 1

	def print_pitch_menu(self):
		"""
		Prints and runs interactive menu for navigating pitches.
		"""
		# Print
		additional_option_number = len(self.session_data[self.session_number]["data"][self.pitcher_name])

		print(format_text("Additional Options".upper(), "program_header"))

		# Download all
		print_option(
			additional_option_number,
			format_text("Download all videos.", "program_text")
		)

		# Go back
		print_option(
			additional_option_number + 1,
			format_text("Go back to list of pitchers.", "program_text")
		)

		print()

		# TEMP
		self.get_videos(self.session_data[self.session_number]["session_id"])

		# Input
		response = self.get_valid_number_input(additional_option_number + 1)

		if response == additional_option_number:
			return

		elif response == additional_option_number + 1:
			self.use_pitch_list_menu = False
			return

	# Everything
	def run(self) -> None:
		"""
		Runs the entire video downloader text menu.
		"""
		while self.keep_going:
			# Setup - runs once at start
			self.print_header()
			self.print_instructions()
			self.request_credentials()
			self.get_access_token()

			# First quit/failure point (cannot connect)
			if not self.keep_going:
				break

			self.prepare_session_list()

			# Menu loop
			self.use_session_list_menu = True
			self.use_pitcher_list_menu = False
			self.use_pitch_list_menu = False

			while self.use_session_list_menu and self.keep_going:
				self.print_session_list()
				self.print_session_menu()

				while self.use_pitcher_list_menu and self.keep_going:
					self.print_pitcher_list()
					self.print_pitcher_menu()

					while self.use_pitch_list_menu and self.keep_going:
						self.print_pitch_list()
						self.print_pitch_menu()

vid_dl = Video_Downloader()
vid_dl.run()