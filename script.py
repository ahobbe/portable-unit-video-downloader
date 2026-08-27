import requests # noqa: I001
from datetime import datetime, timedelta, UTC
import calendar
from collections import defaultdict

class Video_Downloader:
	def __init__(
		self,
		# Default credentials
		identifier: str = "REPLACE ME",
		client_secret: str = "REPLACE ME"
	) -> None:
		self.identifier = identifier
		self.client_secret = client_secret

		self.access_token = ""
		self.sessions_list = []
		self.session_month = ""
		self.session_data = []

		self.keep_going = True

	def welcome_user(self) -> None:
		"""
		Prints program header (and instructions if necessary).
		"""
		# Program header
		print("""\033[0;37m=====================================================================

\033[1;36mTRACKMAN BASEBALL B1 PORTABLE UNIT VIDEO DOWNLOADER

\033[37m=====================================================================\033[0m""")

		# Optional instructions (only if default credentials unmodified)
		if (self.identifier == "REPLACE ME") & (self.client_secret == "REPLACE ME"):
			print("""\n\033[33mPlease provide your Trackman Data API credentials. Credentials can be
generated at: \033[34mhttps://teamportal.trackmanbaseball.com/dataIntegration.

\033[33mIf you do not wish to manually input your credentials every time you
run this script, replace the "REPLACE ME" text inside the identifier
and client_secret variables at the top of this file (lines 9 and 10)
with your actual credentials.\n\033[0m""")

	def request_credentials(self) -> None:
		"""
		Asks for identifier and client secret, keeps asking if the answer is
		left blank ("") or as the default ("REPLACE ME")
		"""
		invalid_inputs = ["REPLACE ME", ""]
		error_message = "\033[1;31mInvalid input. Please try again.\033[0m"

		while self.identifier in invalid_inputs:
			self.identifier = input("\033[0;36mIdentifier: \033[1;37m").strip()

			if self.identifier in invalid_inputs:
				print(error_message)

		while self.client_secret in invalid_inputs:
			self.client_secret = input("\033[0;36mClient secret: \033[1;37m").strip()

			if self.client_secret in invalid_inputs:
				print(error_message)

		print("\033[0m")

	def clear_credentials(self) -> None:
		"""
		Removes credentials.
		"""
		self.identifier = ""
		self.client_secret = ""

	def get_access_token(self) -> None:
		"""
		Request OAuth token from https://login.trackman.com/connect/token.
		"""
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

		while response.status_code != 200:
			print(f"""\033[1;31mFailed to authenticate using \033[1;37m{self.identifier}\033[1;31m and \033[1;37m{self.client_secret}\033[1;31m.
Check your credentials and try again.\n\033[0m""")

			# Reset credentials
			self.clear_credentials()
			self.request_credentials()

			data = {
				"client_id": self.identifier,
				"client_secret": self.client_secret,
				"grant_type": "client_credentials"
			}

			# Try again
			response = requests.post(url, data=data)

		response_data = response.json()
		self.access_token = response_data["access_token"]

		print("\033[1;32mAuthentication was successful.\n\033[0m")

	def get_practice_sessions(self, month: int | str = "current", year: int | str = "current") -> None | list:
		"""
		Get list of all sessions in a month (defaults to present month and year).
		"""
		# Current month and year
		now = datetime.now()

		if month == "current":
			month = now.month

		if year == "current":
			year = now.year

		# Converted to date (12th of month)
		chosen_month = self.session_month = datetime.strptime(f"{year}-{month}-12", "%Y-%m-%d")
		previous_month = chosen_month - timedelta(15)
		next_month = chosen_month + timedelta(24)

		previous_month_day = calendar.monthrange(year, month)[1] - 1 # 2nd to last day

		month_full = calendar.month_name[month]

		print(f"\033[33mRetrieving practice sessions for \033[1;37m{month_full} {year}\033[0;33m...\n\033[0m")

		# Broken in 2 since requests are limited to 30 days at a time.
		# Includes some of previous and next months to avoid weird time
		# zone cutoff issues since it's in UTC.
		date_ranges = [
			[
				datetime(previous_month.year, previous_month.month, previous_month_day, 0, 0, 0, tzinfo=UTC), # 2nd to last day of previous month
				datetime(year, month, 15, 23, 59, 59, tzinfo=UTC) # Till end of 15th of chosen month
			],
			[
				datetime(year, month, 16, 0, 0, 0, tzinfo=UTC), # 16th of chosen month
				datetime(next_month.year, next_month.month, 2, 0, 0, 0, tzinfo=UTC) # 2nd of next month
			]
		]

		sessions_list_temporary = []

		url = "https://dataapi.trackmanbaseball.com/api/v1/discovery/practice/sessions"
		headers = {
			"Authorization": f"Bearer {self.access_token}",
			"Accept": "text/plain",
			"Content-Type": "application/json-patch+json"
		}

		for date_range in date_ranges:
			data = {
				"sessionType": "Pitching",
				"utcDateFrom": date_range[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
				"utcDateTo": date_range[1].strftime("%Y-%m-%dT%H:%M:%SZ")
			}

			response = requests.post(url, headers=headers, json=data)

			if response.status_code != 200:
				print(f"\033[1;31mSomething went wrong ({response.status_code}). Restart the program to try again.\n\033[0m")

				self.keep_going = False
				return

			sessions_list_temporary.extend(response.json())

		return sessions_list_temporary

	def filter_sessions(self, unfiltered_sessions: list) -> None:
		"""
		Removes sessions not locally within selected month.
		"""
		# Clear existing sessions list (just in case needed)
		self.sessions_list = []

		# Add sessions
		for practice_session in unfiltered_sessions:
			# Conversion
			datetime_object = datetime.strptime(practice_session["gameDateLocal"], "%m/%d/%Y %H:%M:%S")
			
			# Manipulation
			pretty_time = datetime_object.strftime("%I:%M:%S %p").lstrip("0")
			
			# Saving
			practice_session["gameDateLocalObject"] = datetime_object
			practice_session["gameDateLocalPretty"] = f"{datetime_object.month}/{datetime_object.day}/{datetime_object.year} {pretty_time}"
			
			# Remove edge UTC dates (based on local time)
			if datetime_object.month == self.session_month.month and datetime_object.year == self.session_month.year:
				self.sessions_list.append(practice_session)

	def get_session_play_data(self) -> None:
		"""
		Gets basic data for each session (pitcher names, pitch counts).
		"""
		headers = {
			"Authorization": f"Bearer {self.access_token}"
		}

		# Clear existing session data (just in case needed)
		self.session_data = []

		for session in self.sessions_list:
			url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/plays/{session["sessionId"]}"

			response = requests.get(url, headers=headers)

			response_data = response.json()

			data_by_pitcher = defaultdict(list)

			for pitch in response_data:
				# Name cleanup
				name = pitch["pitcher"]["pitcher"].split(", ", 1)
				last_name = pitch["pitcher"]["last_name"] = name[0]
				display_name = pitch["pitcher"]["display_name"] = f"{name[1]} {last_name}" # First Last instead of Last, First
				
				data_by_pitcher[display_name].append(pitch)

			summary = []

			for display_name, pitches in data_by_pitcher.items():
				last_name = pitches[0]["pitcher"]["last_name"]
				summary.append(f"{last_name} ({len(pitches)})")

			current_session_data = {
				"session_id": session["sessionId"],
				"summary": summary,
				"data": data_by_pitcher
			}

			self.session_data.append(current_session_data)

	def print_sessions_list(self) -> None:
		"""
		Print a list of all sessions and the pitchers that threw in them.
		"""
		session_number = 1

		print("\033[1;33mSESSIONS\033[0m")

		if len(self.sessions_list) <= 1:
			print("No sessions found.")

		for session in self.sessions_list:
			pitcher_list = ", ".join(pitcher for pitcher in self.session_data[session_number - 1]["summary"])

			print(f"[{session_number:02d}] {session["gameDateLocalPretty"]} ({pitcher_list})")
			session_number += 1

		print("\033[0m")

	def get_practice_sessions_list(self, month: int | str = "current", year: int | str = "current") -> None:
		"""
		Runs all functions needed to generate practice session list.
		"""
		sessions_list_temporary = self.get_practice_sessions(month, year)

		if not self.keep_going:
			return

		self.filter_sessions(sessions_list_temporary)
		self.get_session_play_data()
		self.print_sessions_list()

	def get_session_pitch_data(self, session_id) -> None:
		"""
		Gets ball flight data for pitches in a session.
		"""
		url = f"https://dataapi.trackmanbaseball.com/api/v1/data/practice/plays/{session_id}"
		headers = {
			"Authorization": f"Bearer {self.access_token}"
		}

		response = requests.get(url, headers=headers)

		response_data = response.json()

		print(response_data)

	def set_session_search_range(self) -> None:
		"""
		Set month and year for session search.
		"""
		month = int(input("\033[0;36mEnter a number between 1 (January) and 12 (December): \033[1;37m").strip())
		
		while month < 0 or month > 12:
			print("\033[1;31mInvalid input. Please try again.\n\033[0m")

			month = int(input("\033[0;36mEnter a number between 1 (January) and 12 (December): \033[1;37m").strip())

		year = int(input("\033[0;36mEnter a year number (e.g. 2026): \033[1;37m").strip())

		print("\033[0m")

		self.get_practice_sessions_list(month, year)
	
	def run_session_menu(self) -> None:
		"""
		Printed menu for viewing sessions.
		"""
		# Initial run only
		self.get_practice_sessions_list()

		run_menu = True

		while run_menu:
			additional_option_number = len(self.session_data) + 1

			print("\033[1;33mADDITIONAL OPTIONS\033[0m")
			print(f"[{additional_option_number}] Get sessions for different a month and/or year.\n")

			response = int(input(f"\033[0;36mEnter a number between 1 and {additional_option_number}: \033[1;37m").strip())
			error_message = "\033[1;31mInvalid input. Please try again.\n\033[0m"

			while response < 0 or response > additional_option_number:
				print(error_message)

				response = int(input(f"\033[0;36mEnter a number between 1 and {additional_option_number}: \033[1;37m").strip())

			if response == additional_option_number:
				self.set_session_search_range()

			# go into session, show pitchers and their names and download session pitch data, options to enter pitcher or go back to sessions list
			else:
				self.get_session_pitch_data(self.session_data[response - 1]["session_id"])

		# go into pitcher, show list of pitches w/ type, velo, ivb, hb, rpm - options to download individual pitch videos, all pitch edge, all pitch videos, or go back to pitcher list

	def run(self) -> None:
		"""
		Run functions in order to make script actually do things.
		"""
		functions = [
			self.welcome_user,
			self.request_credentials,
			self.get_access_token,
			self.run_session_menu
		]

		for function in functions:
			function()

			if not self.keep_going:
				break

vid_dl = Video_Downloader()
vid_dl.run()