import base64
from collections.abc import Callable
import configparser
from datetime import datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache
import hashlib
import hmac
import importlib
import inspect
import json
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
from typing import Any
import urllib
import urllib.request
import urllib.parse
import urllib.error
import uuid
from src.PluginTemplate import PluginTemplate
from src.logger import Log
from src.checkarg import checkArg

class Plugins(PluginTemplate):
	_allPlugin:dict = {}
	def __init__(self, logged:Log|Callable|None = None) -> None:
		self.logged = logged if logged is not None else Base().logged
		self._loadedPlugin: PluginTemplate|None = None
		pluginDir = Base().getInfo("scriptLocation") + "/src/plugin/"
		pluginList = [os.path.join(pluginDir,f) for f in os.listdir(pluginDir) if os.path.isfile(os.path.join(pluginDir,f))]
		for pluginPath in pluginList:
			pluginName = os.path.basename(pluginPath)[:-3]
			for name,classFunc in inspect.getmembers(importlib.import_module("src.plugin."+pluginName),inspect.isclass):
				if issubclass(classFunc,PluginTemplate) and hasattr(classFunc,"name") and classFunc.name != PluginTemplate.name:
					self._allPlugin.update({classFunc.name:classFunc})

	def getPluginList(self) -> list:
		return list(self._allPlugin.keys())

	def _loadedPluginCheck(self) -> bool:
		if isinstance(self._loadedPlugin, PluginTemplate):
			return True
		else:
			self.logged("plugin is not loaded")
			self.logged("please load plugin using \"loadPlugin\" function")
			return False

	def loadModule(self, pluginName:str, **args) -> None:
		if pluginName in self._allPlugin:
			self._loadedPlugin = self._allPlugin[pluginName](**args)
			self.logged("load plugin: ",pluginName," success")
		else:
			self.logged("cannot load plugin: ",pluginName)

	def search(self, keyword:str) -> list:
		if not isinstance(self._loadedPlugin, PluginTemplate):
			self._loadedPluginCheck()
			return super().search(keyword)
		return self._loadedPlugin.search(keyword)

	def getSeriesInfo(self, serieid:str) -> dict:
		if not isinstance(self._loadedPlugin, PluginTemplate):
			self._loadedPluginCheck()
			return super().getSeriesInfo(serieid)
		return self._loadedPlugin.getSeriesInfo(serieid)

	def getAuthorInfo(self, authorid:str) -> dict:
		if not isinstance(self._loadedPlugin, PluginTemplate):
			self._loadedPluginCheck()
			return super().getAuthorInfo(authorid)
		return self._loadedPlugin.getAuthorInfo(authorid)

	def getChapterImg(self, chapterid:str) -> list:
		if not isinstance(self._loadedPlugin, PluginTemplate):
			self._loadedPluginCheck()
			return super().getChapterImg(chapterid)
		return self._loadedPlugin.getChapterImg(chapterid)

	def getChapterList(self, serieid:str) -> list:
		if not isinstance(self._loadedPlugin, PluginTemplate):
			self._loadedPluginCheck()
			return super().getChapterList(serieid)
		return self._loadedPlugin.getChapterList(serieid)

class Progress:
	web:bool = False
	_progressLock = threading.Lock()
	def __init__(self,logged:Log|Callable=Log.logged):
		self.logged:Log|Callable = logged
		self._data:dict = {}
		self._data["update"] = {}
		self._data["updateNo"] = []
		for q in Base().queryDB(select=["ext_id","parent_uid","name","plugin","type","status","statusText"],table=["queue"]):
			out = {}
			out["ext_id"] = q["ext_id"] if "ext_id" in q and q["ext_id"] is not None else "Unknown"
			out["name"] = q["name"] if "name" in q and q["name"] is not None else "Unknown"
			out["status"] = q["status"] if "status" in q and q["status"] is not None else "Unknown"
			out["parent_uid"] = q["parent_uid"] if "parent_uid" in q and q["parent_uid"] is not None else ""
			out["provider"] = q["plugin"] if "plugin" in q and q["plugin"] is not None else "Unknown"
			out["type"] = q["type"] if "type" in q and q["type"] is not None else "Unknown"
			out["statusText"] = q["statusText"] if "statusText" in q and q["statusText"] is not None else "Unknown"
			out["progress"] = "100" if "status" in q and q["status"] == "done" else "0"
			out["subprogress"] = "100" if "status" in q and q["status"] == "done" else "0"
			rmm = max(10, min(100, len(self._data["updateNo"])))
			rmc = 0
			while self._data["updateNo"].count(q["ext_id"]) >= 1 and rmc < rmm: (self._data["updateNo"].remove(q["ext_id"]) if q["ext_id"] in self._data["updateNo"] else None); rmc += 1
			self._data["updateNo"].insert(0,q["ext_id"])
			self._data["update"][q["ext_id"]] = out

	def __setitem__(self, key, value):
		self._data[key] = value
		self.send(self._data)

	def __delitem__(self, key):
		if key in self._data:
			del self._data[key]
			self.send(self._data)
		else:
			self.logged(f"Key '{key}' not found for deletion")
			self.send(self._data)

	def __getitem__(self, key):
		return self._data[key]

	def __iter__(self):
		return iter(self._data)

	def __len__(self):
		return len(self._data)

	def send(self,data):
		if self.web:
			from mdweb import sendMessage
			sendMessage(data,msgType="progress")

	def updatelist(self, data={"ext_id":"","name":"","parent_uid":"","provider":"","type":"","status":"pending","statusText":"","progress":"0","subprogress":"0"}):
		dataC = checkArg({
			"input": data,
			"context": [
				{"var":"ext_id", "type":str, "def":"", "req":True},
				{"var":"name", "type":str, "def":"", "req":True},
				{"var":"parent_uid", "type":str, "def":"", "req":False},
				{"var":"provider", "type":str, "def":"", "req":False},
				{"var":"type", "type":str, "def":"", "req":True},
				{"var":"status", "type":str, "def":"pending", "req":True},
				{"var":"statusText", "type":str, "def":"", "req":False},
				{"var":"progress", "type":str, "def":"0", "req":False},
				{"var":"subprogress", "type":str, "def":"0", "req":False},
			]
		})
		if dataC["status"] != "success":
			self.logged(f"WatchedProgress update error: {dataC['data']['msg']}")
			return self._data
		data = dataC["data"]["normal"]

		out = {}
		out["ext_id"] = data["ext_id"] if "ext_id" in data and data["ext_id"] is not None else "Unknown"
		out["name"] = data["name"] if "name" in data and data["name"] is not None else "Unknown"
		out["status"] = data["status"] if "status" in data and data["status"] is not None else "Unknown"
		out["parent_uid"] = data["parent_uid"] if "parent_uid" in data and data["parent_uid"] is not None else ""
		out["provider"] = data["provider"] if "provider" in data and data["provider"] is not None else ""
		out["type"] = data["type"] if "type" in data and data["type"] is not None else ""
		out["statusText"] = data["statusText"] if "statusText" in data and data["statusText"] is not None else "Unknown"
		out["progress"] = data["progress"] if "progress" in data and data["progress"] is not None else "0"
		out["subprogress"] = data["subprogress"] if "subprogress" in data and data["subprogress"] is not None else "0"
		with self._progressLock:
			Base().insereplaceDB(values={"ext_id":data["ext_id"],"parent_uid":out["parent_uid"],"name":out["name"],"plugin":out["provider"],"type":out["type"],"status":out["status"],"statusText":out["statusText"]},table=["queue"])
			rmm = max(10, min(100, len(self._data["updateNo"])))
			rmc = 0
			while self._data["updateNo"].count(data["ext_id"]) >= 1 and rmc < rmm: (self._data["updateNo"].remove(data["ext_id"]) if data["ext_id"] in self._data["updateNo"] else None); rmc += 1
			self._data["updateNo"].insert(0,data["ext_id"])
			self._data["update"][data["ext_id"]] = out
			self.send(self._data)
			return self._data

	def to_dict(self):
		return self._data

	def clearDone(self):
		with self._progressLock:
			doneID = [id for id, info in self._data["update"].items() if info["status"] == "done"]
			for id in doneID:
				del self._data["update"][id]
				while id in self._data["updateNo"]:
					self._data["updateNo"].remove(id)
			self.send(self._data)
			return self._data

	def clear(self):
		with self._progressLock:
			self._data = {}
			self._data["update"] = {}
			self._data["updateNo"] = []
			self.send(self._data)
			return self._data

	def __repr__(self):
		return repr(self._data)

class Base:
	_downloadRateLimitList = {}
	_downloadRateLimitLock = threading.Condition()

	_availableInfo = ["scriptLocation","version","configFile","config","settings","userList","clients","progress","provider","headers","headersPost","queueStopFlag","queueStopLock","runningQueue"]
	_availableInfoReq = {"configFile":["scriptLocation"],"userList":["settings"],"headers":["version"],"headersPost":["headers"]}
	_baseVars = {}
	_baseVarsLock = threading.RLock()
	logged:Log|Callable = Log().logged

	def __init__(self, logged:Log|Callable|None=Log().logged) -> None:
		self.logged: Log | Callable = logged if logged is not None else Base.logged

	def initInfo(self, vars:list=[],force:bool=False) -> None:
		check=checkArg({
			"input": {"vars": vars, "force": force},
			"context": [
				{"var":"vars", "type":list, "def":self._availableInfo},
				{"var":"force", "type":bool, "def":False}
			]
		})
		vars = check["data"]["normal"]["vars"]
		force = check["data"]["normal"]["force"]
		for v in vars:
			if v not in Base._availableInfo:
				self.logged("cannot init info: not in available info")
			if v in Base._availableInfoReq:
				self.initInfo(Base._availableInfoReq[v],force)
			if v in Base._availableInfo and (v not in Base._baseVars or force):
				with Base._baseVarsLock:
					if "scriptLocation" == v:
						Base._baseVars[v] = os.path.abspath(os.path.dirname(sys.argv[0]))
					if "version" == v:
						Base._baseVars[v] = "2.0.0"
					if "configFile" == v:
						Base._baseVars[v] = os.getenv("MIKAN_CONFIG_FILE") if os.getenv("MIKAN_CONFIG_FILE") != None else Base._baseVars["scriptLocation"]+'/config.ini'
					if "config" == v:
						Base._baseVars[v] = Base.readConfig(self)
					if "settings" == v:
						Base._baseVars[v] = Base.readSettings(self)
					if "userList" == v:
						Base._baseVars[v] = json.loads(Base._baseVars["settings"]["webUser"])
					if "clients" == v:
						Base._baseVars[v] = []
					if "progress" == v:
						Base._baseVars[v] = Progress(logged=Base.logged)
					if "provider" == v:
						Base._baseVars[v] = Plugins().getPluginList()
					if "headers" == v:
						Base._baseVars[v] = {'User-Agent': f'mikan/{Base._baseVars["version"]} ({sys.platform}; https://github.com/zero0200-git/mikan)'}
					if "headersPost" == v:
						h = Base._baseVars["headers"].copy()
						h.update({'Content-Type': 'application/json'})
						Base._baseVars[v] = h
					if "queueStopFlag" == v:
						Base._baseVars[v] = False
					if "queueStopLock" == v:
						Base._baseVars[v] = threading.Lock()
					if "runningQueue" == v:
						Base._baseVars[v] = False

	def getInfo(self, key:str) -> Any:
		if key not in Base._availableInfo:
			raise NameError("No info name:",key)
		else:
			if key not in Base._baseVars:
				self.initInfo([key])
			return Base._baseVars[key]

	def setInfo(self, key:str, value:Any) -> Any:
		if key not in Base._availableInfo:
			raise NameError("No info name:",key)
		else:
			if key not in Base._baseVars:
				self.initInfo([key])
			baseType = type(Base._baseVars[key])
			valueType = type(value)
			if baseType != valueType:
				raise TypeError("Not same type",baseType,":",valueType)
			with Base._baseVarsLock:
				Base._baseVars[key] = value

	@staticmethod
	@lru_cache(maxsize=20)
	def requestGet(url:str, logged:Callable=Log().logged) -> dict:
		base = Base(logged=logged)
		headers = base.getInfo("headers")
		logged(f"request: {url}")
		r = {}
		req = urllib.request.Request(url, headers=headers)
		try:
			with urllib.request.urlopen(req) as response:
				r["status"] = response.getcode()
				r["data"] = response.read()
				r["header"] = dict(response.headers)
				try:
					r["text"] = r["data"].decode("utf-8")
				except:
					r["text"] = ""
				try:
					r["json"] = json.loads(r["data"])
				except:
					r["json"] = {}
			logged(f"request: {url} complete")
		except urllib.error.HTTPError as e:
			r["status"] = e.code
			r["text"] = ""
			r["json"] = {}
			logged(f"request: {url} error")
		return r

	@staticmethod
	def requestPost(url:str, logged:Callable=Log().logged, data:dict={}) -> dict:
		base = Base(logged=logged)
		headers = base.getInfo("headersPost")
		postData = urllib.parse.urlencode(data).encode()
		logged(f"request: {url}")
		r = {}
		req = urllib.request.Request(url, headers=headers, data=postData, method="POST")
		try:
			with urllib.request.urlopen(req) as response:
				r["status"] = response.getcode()
				r["data"] = response.read()
				r["header"] = response.headers
				try:
					r["text"] = r["data"].decode("utf-8")
				except:
					r["text"] = ""
				try:
					r["json"] = json.loads(r["data"])
				except:
					r["json"] = {}
			logged(f"request: {url} complete")
		except urllib.error.HTTPError as e:
			r["status"] = e.code
			r["data"] = ""
			r["text"] = ""
			r["json"] = {}
			logged(f"request: {url} error")
		return r

	def downloadPage(self, url:str, location:str, progressCallback:Callable|None=None, limit:int|dict|None=None, _retry:int=0) -> dict:
		limitConfig = None
		if limit is not None:
			host = urllib.parse.urlparse(url).netloc
			if type(limit) is int:
				limitConfig = {"limitname":host,"limitnum":limit,"limittime":60,"limithead":True}
			elif isinstance(limit, dict):
				limitConfig = {
					"limitname":limit.get("limitname", host),
					"limitnum":limit.get("limitnum", limit.get("limit", 5)),
					"limittime":limit.get("limittime", 60),
					"limithead":limit.get("limithead", True)
				}
			else:
				raise TypeError("limit must be an integer, a dictionary, or None")
			if not isinstance(limitConfig["limitname"], str) or limitConfig["limitname"] == "":
				raise ValueError("limitname must be a non-empty string")
			if not isinstance(limitConfig["limitnum"], int) or limitConfig["limitnum"] <= 0:
				raise ValueError("limitnum must be a positive integer")
			if not isinstance(limitConfig["limittime"], (int, float)) or limitConfig["limittime"] <= 0:
				raise ValueError("limittime must be greater than zero")
			if not isinstance(limitConfig["limithead"], bool):
				raise TypeError("limithead must be a boolean")

		def decreaseRateLimitCount(limitname):
			with Base._downloadRateLimitLock:
				state = Base._downloadRateLimitList.get(limitname)
				if state is not None:
					state["count"] = max(0, state["count"] - 1)
					Base._downloadRateLimitLock.notify_all()

		def recordRateLimitHeaders(status, responseHeaders):
			if limitConfig is None:
				return
			headerMap = {str(key).lower(): value for key, value in responseHeaders.items()} if responseHeaders else {}
			try:
				rateLimit = int(headerMap.get("x-ratelimit-limit", 1))
				rateLimitRemaining = int(headerMap.get("x-ratelimit-remaining", 1))
			except (TypeError, ValueError):
				rateLimit, rateLimitRemaining = 1, 1
			shouldWait = status == 429 or (limitConfig["limithead"] and ((rateLimit > 3 and rateLimitRemaining < 2) or (rateLimit <= 3 and rateLimitRemaining < 1)))
			if not shouldWait:
				return
			nextRequest = time.time() + limitConfig["limittime"]
			retryAfter = headerMap.get("x-ratelimit-retry-after")
			if retryAfter is not None:
				try:
					retryAt = float(retryAfter)
					now = time.time()
					nextRequest = retryAt if retryAt > now else now + max(0, retryAt)
				except (TypeError, ValueError):
					pass
			elif "retry-after" in headerMap:
				try:
					nextRequest = time.time() + float(headerMap["retry-after"])
				except (TypeError, ValueError):
					try:
						nextRequest = parsedate_to_datetime(headerMap["retry-after"]).timestamp()
					except (TypeError, ValueError, OverflowError):
						pass
			with Base._downloadRateLimitLock:
				state = Base._downloadRateLimitList.get(limitConfig["limitname"])
				if state is not None:
					state["next"] = max(state["next"], nextRequest)
				Base._downloadRateLimitLock.notify_all()

		speedUnit = ["B","KB","MB","GB","TB","PB"]
		speed = 0
		speedUC = 0
		textLength = 0
		headers = self.getInfo("headers")
		out = {}
		if location != "" and url != "":
			if limitConfig is not None:
				with Base._downloadRateLimitLock:
					state = Base._downloadRateLimitList.setdefault(limitConfig["limitname"], {
						"limit":limitConfig["limitnum"],
						"time":limitConfig["limittime"],
						"count":0,
						"next":0
					})
					state["limit"] = limitConfig["limitnum"]
					state["time"] = limitConfig["limittime"]
					while True:
						wait = state["next"] - time.time()
						if state["count"] < state["limit"] and wait <= 0:
							break
						Base._downloadRateLimitLock.wait(timeout=wait if wait > 0 else None)
					state["count"] += 1
					timer = threading.Timer(limitConfig["limittime"], decreaseRateLimitCount, args=(limitConfig["limitname"],))
					timer.daemon = True
					timer.start()
			os.makedirs(os.path.dirname(location),exist_ok=True)
			req = urllib.request.Request(url, headers=headers)
			self.logged(f"request: {url}")
			try:
				with urllib.request.urlopen(req, timeout=10) as r:
					startTime = time.time()
					out["url"] = url
					out["status"] = r.getcode()
					out["header"] = r.headers
					recordRateLimitHeaders(out["status"], out["header"])
					out["size"] = int(out["header"].get("Content-Length", 0))
					out["cache"] = str(out["header"].get("X-Cache", "MISS"))
					out["data"] = bytes()
					out["download"] = 0
					out["block"] = 4096
					out["start"] = int(time.time())
					out["usedtime"] = 0
					out["speed"] = 0
					out["percent"] = 0

					if out["status"] == 200:
						with open(location+".tmp", "wb") as file:
							while True:
								data = r.read(out["block"])
								if not data:
									break
								file.write(data)
								out["data"] += data
								out["download"] += len(data)
								out["usedtime"] = (time.time() - out["start"]) if (time.time() - out["start"])>1 else 1
								out["speed"] = out["download"] / (time.time() - startTime)

								if out["speed"] > 4_000_000:
									out["block"] = 65536
								elif out["speed"] > 1_000_000:
									out["block"] = 16384
								else:
									out["block"] = 4096

								out["percent"] = out["download"] / out["size"] * 100 if out["size"] else 0
								speed = out["speed"]
								speedUC = 0
								while int(speed) > 1000 and speedUC < len(speedUnit)-1:
									speed = speed/1000
									speedUC += 1
								text = f"\rDownloading: {out["percent"]:.2f}% ({out["download"]}/{out["size"]} bytes) | Speed: {speed:.2f} {speedUnit[speedUC]}/s"
								sys.stdout.write(f"\r{" "*textLength}")
								sys.stdout.write(text)
								sys.stdout.flush()
								textLength = len(text)
								if isinstance(progressCallback,Callable):
									def run_callback():
										try:
											progressCallback(out)
										except Exception as e:
											self.logged(f"Callback error: {e}")
									callbackThread = threading.Thread(target=run_callback, daemon=True)
									callbackThread.start()
									callbackThread.join(timeout=5)
									if callbackThread.is_alive():
										self.logged(f"Callback timeout after 5 seconds")
							sys.stdout.write("\n")
							sys.stdout.flush()
							file.flush()
							file.close()

							os.rename(location+".tmp", location)
							self.logged(f"Image saved as {location}")
					else:
						self.logged("Failed to download image. Status code:", out["status"])
						return out
			except urllib.error.HTTPError as e:
				self.logged(f"HTTP Error: {e.code} - {e.reason} for {url}")
				out["status"] = e.code
				out["header"] = e.headers or {}
				recordRateLimitHeaders(out["status"], out["header"])
				if e.code == 429 and limitConfig is not None and _retry < 3:
					e.close()
					return self.downloadPage(url, location, progressCallback, limit, _retry + 1)
			except urllib.error.URLError as e:
				self.logged(f"URL Error: {e.reason} for {url}")
				out["status"] = 500
			except Exception as e:
				self.logged(traceback.format_exc())
				self.logged(f"Error downloading {url}: {str(e)}")
				out["status"] = 500
		else:
			out["status"] = 404
			self.logged(f"downloadPage no url or location")
		return out

	def customFormat(self, format:str, **data) -> str:
		""" format
		serie #w
		group #w
		authors #w
		artists #w
		volume #w
		chapte #w
		title #w
		page #w
		extensionion #w
		lang_short #w
		"""
		out = {}
		matches = re.findall(r"_%(.*?)\{(.*?)\}(.*?)%_", format)
		result = ""
		last_end = 0
		for match in re.finditer(r"_%(.*?)\{(.*?)\}(.*?)%_", format):
			start, end = match.span()
			result += format[last_end:start]
			result += f"{{{match[2]}}}"
			last_end = end

		result += format[last_end:]
		format = result

		for d in [[m[0], m[1], m[2]] for m in matches]:
			placeholders = re.findall(r"(\w+)(:[^}]*)?", d[1])
			for key, spec in placeholders:
				value = data.get(key, "")
				value = "" if (value is None) or (value=="") else d[0]+str(value)+d[2]
				value = re.sub(r"([\^\<\>\;\?\"\*\|\/\\]*)", "", re.sub(r"(\s*[\:]+\s*)", " - ", value))

				if spec:
					if ": >" in spec:
						value = f" {value}" if value else ""
					elif spec.startswith(":>") or spec.startswith(":0"):
						width_match = re.search(r"(\d+)", spec)
						if width_match is None: continue
						width = int(width_match.group(1))
						if value.replace(".", "", 1).isdigit():
							if "." in value:
								integer_part, decimal_part = value.split(".")
								value = f"{int(integer_part):0{width}}.{decimal_part}"
							else:
								value = f"{int(value):0{width}}"
						else:
							value = f"{value:>{width}}"

				out[key] = value
		return format.format(**out)

	def queryDB(self, select:list=["id"], table:list=["series"], where:dict[str,str|list[str]]={}, whereopt:str="AND") -> list:
		db = sqlite3.connect(self.getInfo("config")["db_location"])
		db.execute('PRAGMA journal_mode=WAL;')
		cr = db.cursor()
		q = "SELECT " + ", ".join(select).lower().replace("drop","").replace(";","") + " FROM " + ", ".join(table).lower().replace("drop","").replace(";","")
		if where:
			params = []
			parts = []
			wo = " " + whereopt.upper().replace("DROP","").replace(";","") + " "
			for key, value in where.items():
				if isinstance(value, (list, tuple)):
					if not value:
						parts.append("0=1")
					else:
						ph = ",".join("?" for _ in value)
						parts.append(f"{key} IN ({ph})")
						params.extend(value)
				else:
					parts.append(f"{key} = ?")
					params.append(value)
			q += " WHERE " + wo.join(parts)
			cr.execute(q, params)
		else:
			cr.execute(q)

		out = [dict(zip([c[0] for c in cr.description] if "*" in select or any(' ' in s for s in select) else select, row)) for row in cr.fetchall()]
		cr.close()
		db.close()
		return out

	def updateDB(self, values:dict={}, table:list=["series"], where:dict={}, whereopt:str="AND") -> None:
		db = sqlite3.connect(self.getInfo("config")["db_location"])
		db.execute('PRAGMA journal_mode=WAL;')
		cr = db.cursor()
		q = "UPDATE " + ", ".join(table).lower().replace("drop","").replace(";","")

		params = []
		if values:
			parts = []
			for key, value in values.items():
				if isinstance(value, (str,int,float,bool,type(None))):
					parts.append(f"{key} = ?")
					params.append(value)
			q += " SET " + ", ".join(parts)
		else:
			raise TypeError("No set value on update")
		if where:
			parts = []
			wo = " " + whereopt.upper().replace("DROP","").replace(";","") + " "
			for key, value in where.items():
				if isinstance(value, (list, tuple)):
					if not value:
						parts.append("0=1")
					else:
						ph = ",".join("?" for _ in value)
						parts.append(f"{key} IN ({ph})")
						params.extend(value)
				else:
					parts.append(f"{key} = ?")
					params.append(value)
			q += " WHERE " + wo.join(parts)
		else:
			raise TypeError("No where value on update")
		cr.execute(q, params)
		db.commit()
		cr.close()
		db.close()

	def insereplaceDB(self, values:dict={}, table:list=["series"]) -> None:
		if not values:
			raise TypeError("No values provided for INSERT OR REPLACE")

		db = sqlite3.connect(self.getInfo("config")["db_location"])
		db.execute('PRAGMA journal_mode=WAL;')
		cr = db.cursor()

		col = list(values.keys())
		val = ", ".join(["?" for _ in col])
		q = f"INSERT OR REPLACE INTO {", ".join(table).lower().replace("drop","").replace(";","")} ({', '.join(col)}) VALUES ({val})"

		params = [values[col] for col in col]
		cr.execute(q, params)

		db.commit()
		cr.close()
		db.close()

	def deleteDB(self, where:dict={}, table:list=["series"], whereopt:str="AND") -> None:
		db = sqlite3.connect(self.getInfo("config")["db_location"])
		db.execute('PRAGMA journal_mode=WAL;')
		cr = db.cursor()
		q = "DELETE FROM " + ", ".join(table).lower().replace("drop","").replace(";","")

		params = []
		if where:
			parts = []
			wo = " " + whereopt.upper().replace("DROP","").replace(";","") + " "
			for key, value in where.items():
				if isinstance(value, (list, tuple)):
					if not value:
						parts.append("0=1")
					else:
						ph = ",".join("?" for _ in value)
						parts.append(f"{key} IN ({ph})")
						params.extend(value)
				else:
					parts.append(f"{key} = ?")
					params.append(value)
			q += " WHERE " + wo.join(parts)
		else:
			raise TypeError("No where value on delete")
		cr.execute(q, params)
		db.commit()
		cr.close()
		db.close()

	def readConfig(self, configFilePath:str="") -> dict:
		if configFilePath == "":
			configFilePath = self.getInfo("configFile")
		conf = {}
		config = configparser.ConfigParser(interpolation=None)
		config.read(configFilePath)
		confDef = {
			"main":{
				"db_location": "'./mikan.db'",
				"db_auto_backup_update": "'true'",
			},
			"web":{
				"ssl_crt_location": "''",
				"ssl_key_location": "''",
				"port": "'8089'",
				"host": "''",
				"token_valid_time": "'86400'",
				"secret": "'your_secret_key_here'",
				"strictlogin": 'false',
				"bypass_local_login": 'true'
			}
		}

		confCount = 0
		for confGroup in confDef:
			if(confGroup in config) == False:
				config[confGroup] = {}
				confCount += 1
			for confName in confDef[confGroup]:
				if (confName in config[confGroup]) == False:
					confCount += 1
				conf[confName] = config.get(confGroup, confName, fallback=confDef[confGroup][confName]).replace("'","")
				config[confGroup][confName] = "'" + conf[confName] + "'"

		if confCount > 0:
			with open(configFilePath, 'w') as configfile:
				config.write(configfile)
		for key in conf.keys():
			if conf[key].startswith("./"):
				conf[key] = conf[key].replace("./",self.getInfo("scriptLocation")+"/",1)
		return conf

	def readSettings(self) -> dict:
		self.checkDB()
		settings = {}
		settingdb = self.queryDB(select=["key","value"],table=["settings"])
		for setting in settingdb:
			settings[setting["key"]] = setting["value"]
		return settings

	def checkDB(self):
		refTables = {
			"author_ref": {
				"author_uid": {"table":"author","col":"uid"},
			},
			"tgroup_ref": {
				"tgroup_uid": {"table":"tgroup","col":"uid"},
			},
			"series_ref": {
				"series_uid": {"table":"series","col":"uid"},
			},
			"series_author": {
				"series_uid": {"table":"series","col":"uid"},
				"author_uid": {"table":"author","col":"uid"},
			},
			"chapter": {
				"series_uid": {"table":"series","col":"uid"},
			},
			"chapter_ref": {
				"chapter_uid": {"table":"chapter","col":"uid"},
			},
			"chapter_tgroup": {
				"chapter_uid": {"table":"chapter","col":"uid"},
				"tgroup_uid": {"table":"tgroup","col":"uid"},
			},
		}
		tables = {
			"author": {
				"uid":         {"pri":True,  "type":"varchar",  "def":""},
				"name":        {"pri":False, "type":"varchar",  "def":""},
				"ignore":      {"pri":False, "type":"boolean",  "def":0},
			},
			"author_ref": {
				"plugin":      {"pri":True,  "type":"varchar",  "def":"mangadex"},
				"ext_id":      {"pri":True,  "type":"varchar",  "def":""},
				"author_uid":  {"pri":False, "type":"varchar",  "def":None},
				"favorite":    {"pri":False, "type":"boolean",  "def":0},
				"deleted":     {"pri":False, "type":"boolean",  "def":0},
			},
			"tgroup": {
				"uid":         {"pri":True,  "type":"varchar",  "def":""},
				"name":        {"pri":False, "type":"varchar",  "def":""},
				"ignore":      {"pri":False, "type":"boolean",  "def":0},
			},
			"tgroup_ref": {
				"plugin":      {"pri":True,  "type":"varchar",  "def":"mangadex"},
				"ext_id":      {"pri":True,  "type":"varchar",  "def":""},
				"tgroup_uid":  {"pri":False, "type":"varchar",  "def":None},
				"fake":        {"pri":False, "type":"boolean",  "def":0},
				"deleted":     {"pri":False, "type":"boolean",  "def":0},
			},
			"series": {
				"uid":         {"pri":True,  "type":"varchar",  "def":""},
				"name":        {"pri":False, "type":"varchar",  "def":""},
				"forcename":   {"pri":False, "type":"varchar",  "def":None},
				"image":       {"pri":False, "type":"blob",     "def":None},
				"imageName":   {"pri":False, "type":"varchar",  "def":""},
				"fixedImage":  {"pri":False, "type":"boolean",  "def":0},
				"priority":    {"pri":False, "type":"integer",  "def":""},
				"h":           {"pri":False, "type":"boolean",  "def":0},
				"nameWarn":    {"pri":False, "type":"boolean",  "def":0},
			},
			"series_ref": {
				"plugin":      {"pri":True,  "type":"varchar",  "def":"mangadex"},
				"ext_id":      {"pri":True,  "type":"varchar",  "def":""},
				"series_uid":  {"pri":False, "type":"varchar",  "def":None},
				"favorite":    {"pri":False, "type":"boolean",  "def":0},
				"lastUpdate":  {"pri":False, "type":"varchar",  "def":""},
				"lastCheck":   {"pri":False, "type":"varchar",  "def":""},
			},
			"series_author": {
				"series_uid":  {"pri":True,  "type":"varchar",  "def":None},
				"author_uid":  {"pri":True,  "type":"varchar",  "def":None},
				"role":        {"pri":True,  "type":"varchar",  "def":"author"},
			},
			"chapter": {
				"uid":         {"pri":True,  "type":"varchar",  "def":""},
				"series_uid":  {"pri":False, "type":"varchar",  "def":None},
				"title":       {"pri":False, "type":"varchar",  "def":""},
				"volume":      {"pri":False, "type":"varchar",  "def":""},
				"chapter":     {"pri":False, "type":"varchar",  "def":""},
				"language":    {"pri":False, "type":"varchar",  "def":""},
				"time":        {"pri":False, "type":"varchar",  "def":""},
				"got":         {"pri":False, "type":"boolean",  "def":0},
			},
			"chapter_ref": {
				"plugin":      {"pri":True,  "type":"varchar",  "def":"mangadex"},
				"ext_id":      {"pri":True,  "type":"varchar",  "def":""},
				"chapter_uid": {"pri":False, "type":"varchar",  "def":None},
			},
			"chapter_tgroup": {
				"chapter_uid": {"pri":True,  "type":"varchar",  "def":None},
				"tgroup_uid":  {"pri":True,  "type":"varchar",  "def":None},
			},
			"queue": {
				"uid":         {"pri":True,  "type":"varchar",  "def":""},
				"type":        {"pri":True,  "type":"varchar",  "def":""},
				"plugin":      {"pri":False, "type":"varchar",  "def":"mangadex"},
				"name":        {"pri":False, "type":"varchar",  "def":""},
				"parent_uid":  {"pri":False, "type":"varchar",  "def":None},
				"status":      {"pri":False, "type":"varchar",  "def":"pending"},
				"statusText":  {"pri":False, "type":"varchar",  "def":"pending"},
			},
			"merged": {
				"old_uid":     {"pri":True,  "type":"varchar",  "def":""},
				"new_uid":     {"pri":False, "type":"varchar",  "def":""},
			},
			"settings": {
				"key":        {"pri":True,  "type":"varchar", "def":""},
				"name":       {"pri":False, "type":"varchar", "def":""},
				"value":      {"pri":False, "type":"varchar", "def":""},
				"user":       {"pri":False, "type":"boolean", "def":""},
				"possible":   {"pri":False, "type":"varchar", "def":""},
			},
			"locks": {
				"id":         {"pri":True,  "type":"varchar", "def":""},
				"pid":        {"pri":False, "type":"integer", "def":""},
				"timestamp":  {"pri":False, "type":"varchar", "def":""},
				"type":       {"pri":False, "type":"varchar", "def":""},
			},
		}
		settings = {
			"dbVersion":      {"name":"Database version (mikan.X)", "value":".".join(self.getInfo("version").split(".")[0:2])+".7", "user":"0", "possible":""},
			"saveDir":        {"name":"Save location", "value":"./mikan/", "user":"1", "possible":""},
			"saveHDir":       {"name":"Save location (H)", "value":"./mikan/h/", "user":"1", "possible":""},
			"saveFormat":     {"name":"", "value":"Individual Images", "user":"", "possible":"Individual Images"},
			"saveName":       {"name":"Save format", "value":"_%{serie}%_/ch_%{chapter:>04}%__%{title: >s}%_ _%{lang_short}%__%[{group}]%_/_%{page:>03}%__%{extension}%_", "user":"1", "possible":""},
			"hSaveName":      {"name":"Save format (h)", "value":"_%{serie}%_/ch_%{chapter:>04}%__%{title: >s}%_ _%{lang_short}%__%[{group}]%_/_%{page:>03}%__%{extension}%_", "user":"1", "possible":""},
			"lastUpdateTime": {"name":"Last manga recheck", "value":"", "user":"0", "possible":""},
			"showCovers":     {"name":"", "value":"yes", "user":"0", "possible":"yes,no"},
			"showCoversH":    {"name":"", "value":"yes", "user":"0", "possible":"yes,no"},
			"retryErrors":    {"name":"", "value":"yes", "user":"0", "possible":"yes,no"},
			"retryTimes":     {"name":"", "value":"100", "user":"0", "possible":""},
			"renameFolder":   {"name":"", "value":"yes", "user":"0", "possible":"yes,no"},
			"languages":      {"name":"Chapter download languages", "value":"en", "user":"1", "possible":""},
			"titleLanguages": {"name":"Manga title languages", "value":"en,jp", "user":"1", "possible":""},
			"coverDir":       {"name":"Cover image location", "value":"_%{serie}%_/cover_%{extension}%_", "user":"1", "possible":""},
			"coverHDir":      {"name":"Cover image location (H)", "value":"_%{serie}%_/cover_%{extension}%_", "user":"1", "possible":""},
			"saveCover":      {"name":"Save cover image", "value":"yes", "user":"1", "possible":"yes,no"},
			"showH":          {"name":"Display H", "value":"yes", "user":"1", "possible":"yes,no"},
			"appBGType":      {"name":"App backgroud type", "value":"color", "user":"1", "possible":"cover,color"},
			"appBGCover":     {"name":"App backgroud cover series id", "value":"", "user":"1", "possible":""},
			"appBGColor":     {"name":"App backgroud color hex", "value":"000000", "user":"1", "possible":""},
			"webUser":        {"name":"Web cilent user", "value":"{ }", "user":"0", "possible":""},
			"ignoreFake":     {"name":"Ignore chapter from official/fake group", "value":"yes", "user":"1", "possible":"yes,no"},
			"AutoQueue":      {"name":"Auto add new chapter to queue", "value":"yes", "user":"1", "possible":"yes,no"},
		}

		try:
			dbv = ""
			if os.path.isfile(self.getInfo("config")["db_location"]):
				db = sqlite3.connect(self.getInfo("config")["db_location"])
				db.execute('PRAGMA journal_mode=WAL;')
				cursor = db.cursor()
				cursor.execute("SELECT value FROM settings WHERE key='dbVersion'")
				result = cursor.fetchone()
				cursor.close()
				db.close()
				if result is None:
					raise AssertionError("Database version not found")
				elif result[0] != settings["dbVersion"]["value"]:
					dbv = result[0]
					raise AssertionError(f"Database version mismatch (expected {settings["dbVersion"]["value"]} but found {result[0]})")
			else:
				raise AssertionError("Database file not found")
		except Exception as e:
			self.logged(f"Database verify error: {e}")
			self.logged(traceback.format_stack())
			try:
				dbLo = self.getInfo("config")["db_location"]
				doBackup = self.getInfo("config")["db_auto_backup_update"].lower() == "true" and os.path.isfile(dbLo) and os.access(os.path.dirname(os.path.abspath(dbLo)), os.W_OK)
				needV2 = False
				if os.path.isfile(dbLo):
					chk = sqlite3.connect(dbLo)
					try:
						names = {r[0] for r in chk.execute("SELECT name FROM sqlite_master WHERE type='table'")}
					finally:
						chk.close()
					needV2 = "series" in names and "series_ref" not in names and dbv == "1.4.6"
					if dbv.split(".")[0] == "1" and needV2 != True:
						self.logged("Database version is 1.x.x but not 1.4.6. Please update mikan to version 1.4.1 to migrate database or remove current database file to generate new database.")
						raise SystemExit(f"Database version is 1.x.x but not 1.4.6. Please update mikan to version 1.4.1 to migrate database or remove current database file to generate new database.")
				if needV2:
					from src.db2update import updateDB as updateDBv2
					self.logged("Database uses the 1.x schema, updating to 2.0...")
					updateDBv2(dbLo, logged=self.logged, autoBackup=doBackup, newVersion=settings["dbVersion"]["value"])
				if doBackup and not needV2:
					backupLoc = self.getInfo("config")["db_location"] + "_" + datetime.fromisoformat(datetime.now().isoformat()).strftime('%Y%m%d%H%M%S') + ".bak"
					self.logged(f"Backing up database to {backupLoc}...")
					try:
						with open(self.getInfo("config")["db_location"], 'rb') as original_db:
							with open(backupLoc, 'wb') as backup_db:
								backup_db.write(original_db.read())
					except Exception as be:
						self.logged(traceback.format_exc())
						self.logged(f"Error during backup: {be}")
						self.logged(f"Cannot backup database, aborting update and exit...")
						sys.exit(1)
						return False
					self.logged("Backup completed")
				db = sqlite3.connect(self.getInfo("config")["db_location"])
				db.execute('PRAGMA journal_mode=WAL;')
				cursor = db.cursor()
				self.logged(f"Checking database from {self.getInfo("config")["db_location"]}...")
				for table in tables:
					self.logged(f"Checking table {table}...")
					cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",(table,))
					result = cursor.fetchone()
					if result is None:
						self.logged(f"Creating {table} table...")
						t = f"CREATE TABLE {table} ("
						pri = []
						for col in tables[table]:
							t = t + f"{col} {tables[table][col]["type"].upper()} {"DEFAULT NULL" if "def" not in tables[table][col] or tables[table][col]["def"] is None else f" DEFAULT '{tables[table][col]["def"]}'"}"
							if tables[table][col]["pri"] == True:
								pri.append(col)
							if table in refTables:
								if col in refTables[table]:
									t = t + f" REFERENCES {refTables[table][col]["table"]}({refTables[table][col]["col"]})"
							t = t + ", "
						t = f"{t.rstrip(", ")}{"" if len(pri) == 0 else ", PRIMARY KEY(" + ",".join(pri) + ")"})"
						cursor.execute(t)
						db.commit()
					else:
						replace = False
						cursor.execute(f"PRAGMA table_info({table})")
						result = cursor.fetchall()
						tbCols = [c[1] for c in result]
						if len(result) != len(tables[table]):
							replace = True
						else:
							for col in result:
								if col[1] not in tables[table]:
									replace = True
									break
								elif col[2].lower() != tables[table][col[1]]["type"].lower():
									replace = True
									break
								elif col[4] is None and ("def" in tables[table][col[1]] and tables[table][col[1]]["def"] is not None):
									replace = True
									break
								elif col[5] < 1 and tables[table][col[1]]["pri"] == True:
									replace = True
									break
						if table in refTables:
							for col in refTables[table]:
								cursor.execute(f"PRAGMA foreign_key_list({table})")
								fkeys = cursor.fetchall()
								found = False
								for fk in fkeys:
									if fk[3] == col and fk[2] == refTables[table][col]["table"] and fk[4] == refTables[table][col]["col"]:
										found = True
										break
								if found == False:
									replace = True
									break
						if replace == True:
							self.logged(f"Needing to update table {table}...")
							for col in tbCols:
								if col not in tables[table]:
									self.logged(f"Cannot update table {table} automatically because {col} is no longer in new db version, need manual update, aborting...")
									raise Exception(f"Cannot update table {table} because {col} is no longer in new db version")
							db.execute('PRAGMA foreign_keys=OFF;')
							cursor.execute(f"DROP TABLE IF EXISTS {table}_new")
							self.logged(f"Creating new table {table}_new...")
							t = f"CREATE TABLE {table}_new ("
							pri = []
							for col in tables[table]:
								t = t + f"{col} {tables[table][col]["type"].upper()} {"DEFAULT NULL" if "def" not in tables[table][col] or tables[table][col]["def"] is None else f" DEFAULT '{tables[table][col]["def"]}'"}"
								if tables[table][col]["pri"] == True:
									pri.append(col)
								if table in refTables:
									if col in refTables[table]:
										t = t + f" REFERENCES {refTables[table][col]["table"]}({refTables[table][col]["col"]})"
								t = t + ", "
							t = f"{t.rstrip(", ")}{"" if len(pri) == 0 else ", PRIMARY KEY(" + ",".join(pri) + ")"})"
							cursor.execute(t)
							db.commit()
							self.logged(f"Copying data from {table} to {table}_new...")
							mv = f"INSERT INTO {table}_new ({",".join(tbCols)}) SELECT {",".join(tbCols)} FROM {table}"
							cursor.execute(mv)
							db.commit()
							self.logged(f"Replacing {table} with {table}_new...")
							cursor.execute(f"DROP TABLE {table}")
							cursor.execute(f"ALTER TABLE {table}_new RENAME TO {table}")
							db.commit()
							db.execute('PRAGMA foreign_keys=ON;')
							db.commit()

				self.logged(f"Checking settings table...")
				cursor.execute("SELECT key FROM settings")
				avaliableSettings = [s[0] for s in cursor.fetchall()]
				for setting in settings:
					settingKey = setting
					settingName = settings[setting]["name"]
					settingValue = settings[setting]["value"]
					settingUser = settings[setting]["user"]
					settingPossible = settings[setting]["possible"]
					if setting not in avaliableSettings:
						self.logged(f"Add settings {setting}...")
						cursor.execute("INSERT INTO settings (key,name,value,user,possible) VALUES (?,?,?,?,?)",(settingKey,settingName,settingValue,settingUser,settingPossible,))
						db.commit()
					else:
						cursor.execute("UPDATE settings SET name = ?, user = ?, possible = ? WHERE key = ?",(settingName,settingUser,settingPossible,settingKey,))
						db.commit()
					if settingKey == "dbVersion":
						cursor.execute("UPDATE settings SET value = ? WHERE key = ?",(settingValue,settingKey,))
						db.commit()

				cursor.close()
				db.close()
				self.logged("Database checking completed")
			except (sqlite3.Error,Exception) as e:
				self.logged(traceback.format_exc())
				self.logged(f"Error: {e}")
				self.logged("Database checking failed, exiting...")
				sys.exit(1)
				return False
			return True

	def hashPassword(self, password):
		salt = os.urandom(16)
		pwdHash = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100000)
		return base64.b64encode(salt + pwdHash).decode('ascii')

	def verifyPassword(self, storedPWD, providePWD):
		storedPWD = base64.b64decode(storedPWD)
		salt = storedPWD[:16]
		storedPWDHash = storedPWD[16:]
		pwdhash = hashlib.pbkdf2_hmac('sha256', providePWD.encode('utf-8'), salt, 100000)
		return hmac.compare_digest(storedPWDHash, pwdhash)

	def setQueueStop(self,val:bool):
		with self.getInfo("queueStopLock"):
			self.setInfo("queueStopFlag",bool(val))
	def isQueueStop(self):
		with self.getInfo("queueStopLock"):
			return self.getInfo("queueStopFlag")

	def dbLock(self, lockID, lockType="queue"):
		try:
			db = sqlite3.connect(self.getInfo("config")["db_location"])
			cr = db.cursor()

			cr.execute("DELETE FROM locks WHERE timestamp < datetime('now', '-1 hour')")
			cr.execute("SELECT pid FROM locks WHERE id=? AND type=?", (lockID, lockType))

			row = cr.fetchone()
			if row:
				try:
					os.kill(row[0], 0)
					return False
				except OSError:
					cr.execute("DELETE FROM locks WHERE id=? AND type=?", (lockID, lockType))

			cr.execute("INSERT INTO locks (id, pid, timestamp, type) VALUES (?, ?, datetime('now'), ?)", (lockID, os.getpid(), lockType))
			db.commit()
			return True
		except sqlite3.Error:
			return False
		finally:
			db.close()
	def dbUnlock(self, lockID, lockType="queue"):
		try:
			db = sqlite3.connect(self.getInfo("config")["db_location"])
			cr = db.cursor()
			cr.execute("DELETE FROM locks WHERE id=? AND type=? AND pid=?", (lockID, lockType, os.getpid()))
			db.commit()
		except sqlite3.Error:
			return False
		finally:
			db.close()

	def getUUID(self) -> str:
		return str(getattr(uuid, "uuid7", uuid.uuid4)())

class Process:
	def __init__(self, logged:Log|Callable|None=None) -> None:
		self.logged:Log|Callable = logged if logged != None or isinstance(logged,Log) or isinstance(logged,Callable) else Base().logged
		self.base:Base = Base(self.logged)
		self.progress:Progress = self.base.getInfo("progress")

	def addSeries(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"id", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		status=""
		self.logged(f"Adding: {args["id"]}")

		seriesdb = self.base.queryDB(select=["ext_id"],table=["series_ref"],where={"ext_id":args["id"],"plugin":args["provider"]})
		if len(seriesdb) > 0:
			status="Already added"
		else:
			if args["provider"] in self.base.getInfo("provider"):
				mod = Plugins(self.logged)
				mod.loadModule(args["provider"], logged=self.logged)
				dataSeries = mod.getSeriesInfo(args["id"])
				uid = self.base.getUUID()
				sval = {
					"uid":uid,
					"name":dataSeries["serie_original"],
					"forcename":dataSeries["serie_original"],
					"imageName":dataSeries["cover_id"],
					"image":dataSeries["cover"],
					"fixedImage":"0",
					"priority":"0",
					"h":"0", 
					"nameWarn":"0"
				}
				self.base.insereplaceDB(table=["series"],values=sval)
				sfval = {
					"series_uid":uid,
					"ext_id":args["id"],
					"favorite":"0",
					"lastUpdate":dataSeries["lastUpdate"],
					"lastCheck":datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
					"plugin":args["provider"]
				}
				self.base.insereplaceDB(table=["series_ref"],values=sfval)
				status = f"Added: {dataSeries["serie_original"]}"

				thread=[]
				for a in dataSeries["author"] + dataSeries["artist"]:
					thread.append(threading.Thread(target=self.addAuthor,args=({"id":a,"provider":args["provider"]},)))
				for t in thread:
					t.start()
				for t in thread:
					t.join()

				for a in dataSeries["author"]:
					auid = self.base.queryDB(select=["author_uid"],table=["author_ref"],where={"ext_id":a,"plugin":args["provider"]})
					if len(auid) > 0:
						self.base.insereplaceDB(table=["series_author"],values={"series_uid":uid, "author_uid": auid[0]["author_uid"], "role": "author"})
					else:
						self.logged(f"Failed to add author({a}) for series{uid}")
				for a in dataSeries["artist"]:
					auid = self.base.queryDB(select=["author_uid"],table=["author_ref"],where={"ext_id":a,"plugin":args["provider"]})
					if len(auid) > 0:
						self.base.insereplaceDB(table=["series_author"],values={"series_uid":uid, "author_uid": auid[0]["author_uid"], "role": "artist"})
					else:
						self.logged(f"Failed to add author({a}) for series{uid}")
				status=f"Series {dataSeries["serie_original"]} added"
			else:
				status = "Not valid provider"

		self.logged(status)
		return {"status":status}

	def addAuthor(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"id", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		status=""
		self.logged(f"Adding: {args["id"]}")

		authordb = self.base.queryDB(select=["ext_id"],table=["author_ref"],where={"ext_id":args["id"],"plugin":args["provider"]})
		if len(authordb) > 0:
			status=f"Already added: {args["id"]}"
		else:
			if args["provider"] in self.base.getInfo("provider"):
				mod = Plugins(self.logged)
				mod.loadModule(args["provider"], logged=self.logged)
				author = mod.getAuthorInfo(args["id"])
				if author["status"] == 200:
					uid = self.base.getUUID()
					aval = {"uid":uid, "name":author["name"], "ignore":"0"}
					self.base.insereplaceDB(table=["author"],values=aval)
					afval = {"author_uid":uid, "ext_id":author["id"], "plugin":author["provider"], "favorite":"0", "deleted":"0"}
					self.base.insereplaceDB(table=["author_ref"],values=afval)
					status = f"Added: {args["id"]}"
				else:
					status = f"Failed to add: {args["id"]} ({author["status"]})"

		self.logged(status)
		return {"status":status}

	def updateSerie(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"id", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		status=""
		self.logged(f"Updating: {args["id"]}")

		if args["provider"] in self.base.getInfo("provider"):
			manga = self.base.queryDB(select=["id"],table=["series"],where={"id":args["id"]})
			if len(manga) > 0 and args["id"] == manga[0]["id"]:
				mod = Plugins(self.logged)
				mod.loadModule(args["provider"], logged=self.logged)
				dataSerie = mod.getSeriesInfo(args["id"])

				self.base.updateDB(values={"name":dataSerie["serie_original"], "lastUpdate":dataSerie["lastUpdate"], "author":",".join(dataSerie["author"]), "artist":",".join(dataSerie["artist"]), "imageName":dataSerie["cover_id"], "image":dataSerie["cover"], "lastCheck":datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, table=["series"], where={"id":args["id"],"plugin":args["provider"]})
				status = f"Updated: {dataSerie["serie_original"]}"

				thread=[]
				for a in dataSerie["author"] + dataSerie["artist"]:
					thread.append(threading.Thread(target=self.addAuthor,args=({"id":a,"provider":args["provider"]},)))
				for t in thread:
					t.start()
				for t in thread:
					t.join()
		else:
			status="Not valid id/provider"

		self.logged(status)
		return {"status":status}

	def downloadChapter(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"chapteruid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		status=""
		chapterid = checkInput["data"]["normal"]["chapteruid"]

		chapterdb = self.base.queryDB(
			select=["uid","series_uid","title","chapter","volume","language","chapter_ref.plugin AS plugin","chapter_ref.ext_id AS ext_id"],
			table=["chapter" " LEFT JOIN chapter_ref ON chapter_ref.chapter_uid=chapter.uid"],
			where={"uid":chapterid}
		)
		if len(chapterdb)>0:
			for cdb in chapterdb:
				seriesdb = self.base.queryDB(
					select=["uid","name","forcename","h"],
					table=["series"],
					where={"uid":cdb["series_uid"]}
				)
				if len(seriesdb)>0:
					sdb = seriesdb[0]
					chapteruid = cdb["uid"]
					seriesuid = sdb["uid"]
					if cdb["plugin"] in self.base.getInfo("provider"):
						progressInfo = {
							"ext_id": cdb["ext_id"],
							"name": sdb["name"] if sdb["forcename"]==None or sdb["forcename"]=="" else sdb["forcename"],
							"parent": seriesuid,
							"provider": cdb["plugin"],
							"type": "chapter",
							"status": "downloading",
							"statusText": f"getting chapter{" "+cdb['title'] if cdb['title']!=None or cdb['title']!="" else ""} info",
							"progress": "0",
							"subprogress": "0"
						}
						self.progress.updatelist(progressInfo)
						
						settings = self.base.getInfo("settings")
						location = settings["saveHDir"] if sdb["h"]==True else settings["saveDir"]
						format = settings["hSaveName"] if sdb["h"]==True else settings["saveName"]
						author = [a["name"] for a in self.base.queryDB(
							select=["author.name AS name"],
							table=["series_author" " LEFT JOIN author ON author.uid=series_author.author_uid"],
							where={"series_uid":seriesuid,"role":"author"}
						)]
						artist = [a["name"] for a in self.base.queryDB(
							select=["author.name AS name"],
							table=["series_author" " LEFT JOIN author ON author.uid=series_author.author_uid"],
							where={"series_uid":seriesuid,"role":"artist"}
						)]
						tgroup = [g["name"] for g in self.base.queryDB(
							select=["tgroup.name AS name"],
							table=["chapter_tgroup" " LEFT JOIN tgroup ON tgroup.uid=chapter_tgroup.tgroup_uid"],
							where={"chapter_uid":chapteruid},
							whereopt="OR"
						)]

						chapterData = {
							"provider": cdb["plugin"],
							"serie_id": seriesuid,
							"author": ",".join(author),
							"artist": ",".join(artist),
							"group": ",".join(tgroup),
							"authors_artists": ",".join(author + artist),
							"serie_original": sdb["name"],
							"serie_force": sdb["forcename"] if sdb["forcename"] != None else "",
							"serie": sdb["name"] if sdb["forcename"] == None or sdb["forcename"] == "" else sdb["forcename"],
							"serie_id": seriesuid if seriesuid != None else "",
							"volume": cdb["volume"] if cdb["volume"] != None else "0",
							"chapter": cdb["chapter"] if cdb["chapter"] != None else "0",
							"title": cdb["title"] if cdb["title"] != None else "",
							"lang_short": cdb["language"]
						}

						progressInfo.update({
							"statusText": f"downloading {chapterData['title']} info",
							"progress": "20",
							"subprogress": "100"
						})
						self.progress.updatelist(progressInfo)
						mod = Plugins(self.logged)
						mod.loadModule(chapterData["provider"], logged=self.logged)
						img = mod.getChapterImg(cdb["ext_id"])
						
						if len(img) == 0:
							progressInfo.update({
								"status": "failed",
								"statusText": f"failed to download {chapterData['title']} (no data)",
								"progress": "100",
								"subprogress": "100"
							})
							self.progress.updatelist(progressInfo)
							status = f"failed to download {chapterData['title']} (no data)"
							self.logged(status)
						else:
							for image in img:
								progressInfo.update({
									"statusText": f"downloading chapter {chapterData['title']} page {image["page"]}/{len(img)}",
									"progress": str(round(((image["page"]-1)/len(img))*80+20,2)),
									"subprogress": str(round(((image["page"]-1)/len(img))*100,2))
								})
								self.progress.updatelist(progressInfo)
								chapterData["page"] = image["page"]
								chapterData["extension"] = image["extension"]
								chapterData["time"] = datetime.fromisoformat(datetime.now().isoformat()).strftime('%Y-%m-%d %H:%M:%S')
								def percentCall(data):
									checkInput = checkArg({
										"input":data,
										"context":[{"var":"percent", "type":float, "req":True}]
									})
									if checkInput["status"]=="success":
										progressInfo.update({
										"subprogress": str(round(((image["page"]-1)/len(img))*100 + checkInput["data"]["normal"]["percent"]/len(img), 2)),
										})
										self.progress.updatelist(progressInfo)

								requestPage = self.base.downloadPage(url=image["url"], location=self.base.customFormat(location+format, **chapterData), progressCallback=percentCall, limit=image.get("limit"))
								if "callback" in image and isinstance(image["callback"],Callable):
									def run_callback():
										try:
											image["callback"](requestPage)
										except Exception as e:
											self.logged(f"Callback error: {e}")
									callbackThread = threading.Thread(target=run_callback, daemon=True)
									callbackThread.start()
									callbackThread.join(timeout=5)
									if callbackThread.is_alive():
										self.logged(f"Callback timeout after 5 seconds")
								if requestPage["status"] != 200:
									self.logged(f"Download {chapterData['serie']} - chapter {chapterData['chapter']} failed. (page:{image["page"]} url:{image["url"]})")
									progressInfo.update({
										"status": "failed",
										"statusText": f"download chapter {chapterData['title']} failed (page:{image["page"]})",
										"progress": "100",
									})
									self.progress.updatelist(progressInfo)
									status = f"failed to download {chapterData['title']} (not ok)"
									return {"status":status}
							self.base.updateDB(table=["chapter"], values={"got":1}, where={"uid":chapteruid})
							self.logged(f"Download {chapterData['serie']} - chapter {chapterData['chapter']} success.")
							progressInfo.update({
								"status": "done",
								"statusText": f"download chapter {chapterData['title']} success",
								"progress": "100",
								"subprogress": "100"
							})
							self.progress.updatelist(progressInfo)
							status = f"download chapter {chapterData['title']} success"
					else:
						status = "not valid provider "+cdb["plugin"]
						self.logged(status)
				else:
					status = "not found series "+cdb["series_uid"]
					self.logged(status)
		else:
			status = "not found chapter "+chapterid
			self.logged(status)
		return {"status":status}

	def markGroupsProp(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"groupid", "type":str, "req":True},
				{"var":"provider", "type":str, "req":False, "def":""}
			]
		})
		if checkInput["status"]=="failed": return {"status":checkInput["data"]["msg"]}
		groupid = checkInput["data"]["normal"]["groupid"]
		provider = checkInput["data"]["normal"]["provider"]
		VALID_PROPS = [
			{"table":"tgroup","col":"uid","val":groupid,"prop":[
				{"name":"ignore","type":bool}
			]},
			{"table":"tgroup_ref","col":"tgroup_uid","val":groupid,"prop":[
				{"name":"fake","type":bool},
				{"name":"deleted","type":bool}
			]}
		]
		groupdb = self.base.queryDB(
			select=["tgroup.uid AS uid","tgroup.ignore AS ignore","tgroup_ref.fake AS fake","tgroup_ref.deleted AS deleted","tgroup_ref.plugin AS plugin"],
			table=["tgroup LEFT JOIN tgroup_ref ON tgroup_ref.tgroup_uid=tgroup.uid"],
			where={"uid":groupid, **({"tgroup_ref.plugin":provider} if provider else {})}
		)

		if len(groupdb)<1 or groupdb[0]["uid"]!=groupid: return {"status":"No match group"}
		if any(p["name"] in args for p in VALID_PROPS[1]["prop"]):
			if not provider: groupdb[0].update({p["name"]:None for p in VALID_PROPS[1]["prop"] if p["name"] in args and any(r[p["name"]] != groupdb[0][p["name"]] for r in groupdb)})
			if groupdb[0]["plugin"] is None: return {"status":"No match group plugin"}
		checkInput = checkArg({
			"input":args,
			"context": [{"var": p["name"], "type": p["type"], "req": False, "def": groupdb[0][p["name"]]} for t in VALID_PROPS for p in t["prop"]]
		})
		if checkInput["status"]=="failed": return {"status":checkInput["data"]["msg"]}
		val = checkInput["data"]["normal"]
		valInc = {}
		for table in VALID_PROPS:
			tid = table["table"]+table["col"]+table["val"]
			for prop in table["prop"]:
				if prop["type"] == bool and prop["name"] in args:
					if val[prop["name"]] != groupdb[0][prop["name"]]:
						if tid not in valInc: valInc.update({tid:{"table":table["table"],"col":table["col"],"val":table["val"],"prop":[]}})
						valInc[tid]["prop"].append({"name":prop["name"],"value":val[prop["name"]]})
				if prop["type"] == str and prop["name"] in args:
					if val[prop["name"]] != groupdb[0][prop["name"]]:
						if tid not in valInc: valInc.update({tid:{"table":table["table"],"col":table["col"],"val":table["val"],"prop":[]}})
						valInc[tid]["prop"].append({"name":prop["name"],"value":val[prop["name"]] if val[prop["name"]]!="" else None})

		for t in valInc:
			table = valInc[t]
			sval = {}
			for prop in table["prop"]:
				sval.update({prop["name"]:prop["value"]})
			if len(sval) != 0:
				swhare = {table["col"]:table["val"]}
				if table["table"] == "tgroup_ref" and provider: swhare["plugin"] = provider
				self.base.updateDB(values=sval, table=[table["table"]], where=swhare)

		return {"status":"Saved"}

	def markSerieProp(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[{"var":"seriesid", "type":str, "req":True}]
		})
		if checkInput["status"]=="failed": return {"status":checkInput["data"]["msg"]}
		seriesid = checkInput["data"]["normal"]["seriesid"]
		VALID_PROPS = [
			{"table":"series","col":"uid","val":seriesid,"prop":[
				{"name":"h","type":bool},
				{"name":"forcename","type":str}
			]}
		]
		seriedb = self.base.queryDB(
			select=["uid","forcename","h"],
			table=["series"],
			where={"uid":seriesid}
		)

		if len(seriedb)<1 or seriedb[0]["uid"]!=seriesid: return {"status":"No match series"}
		checkInput = checkArg({
			"input":args,
			"context": [{"var": p["name"], "type": p["type"], "req": False, "def": seriedb[0][p["name"]]} for t in VALID_PROPS for p in t["prop"]]
		})
		if checkInput["status"]=="failed": return {"status":checkInput["data"]["msg"]}
		val = checkInput["data"]["normal"]
		valInc = {}
		for table in VALID_PROPS:
			tid = table["table"]+table["col"]+table["val"]
			for prop in table["prop"]:
				if prop["type"] == bool and prop["name"] in args:
					if val[prop["name"]] != seriedb[0][prop["name"]]:
						if tid not in valInc: valInc.update({tid:{"table":table["table"],"col":table["col"],"val":table["val"],"prop":[]}})
						valInc[tid]["prop"].append({"name":prop["name"],"value":val[prop["name"]]})
				if prop["type"] == str and prop["name"] in args:
					if val[prop["name"]] != seriedb[0][prop["name"]]:
						if tid not in valInc: valInc.update({tid:{"table":table["table"],"col":table["col"],"val":table["val"],"prop":[]}})
						valInc[tid]["prop"].append({"name":prop["name"],"value":val[prop["name"]] if val[prop["name"]]!="" else None})

		for t in valInc:
			table = valInc[t]
			sval = {}
			for prop in table["prop"]:
				sval.update({prop["name"]:prop["value"]})
			if len(sval) != 0:
				self.base.updateDB(values=sval, table=[table["table"]], where={table["col"]:table["val"]})

		return {"status":"Saved"}

	def markChapterProp(self, args:dict) -> dict:
		status=""
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"id", "type":str, "req":True},
				{"var":"serie", "type":str, "req":True},
				{"var":"provider", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": status=checkInput["data"]["msg"];return {"status":status}
		info = checkInput["data"]["normal"]
		chapterdb = self.base.queryDB(select=["id","serie","plugin"],table=["chapter"],where={"id":args["id"],"series":args["serie"],"plugin":args["provider"]})
		if len(chapterdb)>0 and chapterdb[0]["id"]==args["id"] and chapterdb[0]["series"]==args["serie"] and chapterdb[0]["plugin"]==args["provider"]:
			checkInput = checkArg({
				"input":args,
				"context":[{"var":"get", "type":bool, "req":False, "def":chapterdb[0]["get"]}]
			})
			if checkInput["status"]=="failed": status=checkInput["data"]["msg"];return {"status":status}
			args = checkInput["data"]["normal"]
			args.update(info)
			self.base.updateDB(values={"get":args["get"]}, table=["chapter"], where={"id":args["id"],"series":args["serie"],"plugin":args["provider"]})
			status = "Saved"
		else:
			status = "No match chapter"
		return {"status":status}

	def updateCover(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"id", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]
		status = ""

		settings = self.base.getInfo("settings")
		seriedb = self.base.queryDB(select=["id","name","forcename","plugin","h"],table=["series"],where={"id":args["id"],"plugin":args["provider"]})
		if seriedb and args["id"] == seriedb[0]["id"] and seriedb[0]["plugin"] in self.base.getInfo("provider"):
			progressInfo = {
				"id": seriedb[0]["id"],
				"name": seriedb[0]["name"] if seriedb[0]["forcename"]==None or seriedb[0]["forcename"]=="" else seriedb[0]["forcename"],
				"parent": seriedb[0]["id"],
				"provider": seriedb[0]["plugin"],
				"type": "cover",
				"status": "downloading",
				"statusText": "downloading cover",
				"progress": "0",
				"subprogress": "0"
			}
			self.progress.updatelist(progressInfo)
			mod = Plugins(self.logged)
			mod.loadModule(args["provider"], logged=self.logged)
			data = mod.getSeriesInfo(args["id"])
			progressInfo.update({
				"statusText": "downloaded cover",
				"progress": "30",
				"subprogress": "100",
			})
			self.progress.updatelist(progressInfo)
			data["extension"] = data["cover_extension"]
			data["artist"] = data["artist_string"]
			data["author"] = data["author_string"]


			progressInfo.update({
				"status": "saving",
				"statusText": "saving cover to db",
				"progress": "40",
				"subprogress": "0",
			})
			self.progress.updatelist(progressInfo)
			self.base.updateDB(values={"imageName":data["cover_id"], "image":data["cover"]},table=["series"],where={"id":data["id"]})
			progressInfo.update({
				"status": "saving" if settings["saveCover"]=="yes" else "done",
				"statusText": "saved cover to db",
				"progress": "60" if settings["saveCover"]=="yes" else "100",
				"subprogress": "100",
			})
			self.progress.updatelist(progressInfo)

			if settings["saveCover"] == "yes":
				progressInfo.update({
					"statusText": "saving cover to file",
					"progress": "80",
					"subprogress": "0",
				})
				self.progress.updatelist(progressInfo)
				format = settings["coverDir"]
				lo = settings["saveDir"]

				if seriedb[0]["h"] == "1":
					format = settings["coverHDir"]
					lo = settings["saveHDir"]
				lo = self.base.customFormat(lo+format, **data)

				os.makedirs(os.path.dirname(lo),exist_ok=True)
				with open(lo, "wb") as file:
					file.write(data["cover"])
				self.logged(f"Cover saved as {lo}")
				progressInfo.update({
					"status": "done",
					"statusText": "saved cover to file",
					"progress": "100",
					"subprogress": "100",
				})
				self.progress.updatelist(progressInfo)
		else:
			self.logged("Not valid id/provider")
			status = "Not valid id/provider"
		return {"status":status}

	def getChapterList(self,args):
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"id", "type":str, "req":True},
				{"var":"toqueue", "type":str, "def":self.base.getInfo("settings")["AutoQueue"]}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]
		natsort = lambda s: [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s or '')]
		settings = self.base.getInfo("settings")
		status = ""

		seriedb = self.base.queryDB(
			select=["series.uid AS uid","series_ref.ext_id AS ext_id","series.name AS name","series.forcename AS forcename","series.h AS h","series_ref.plugin AS plugin"],
			table=["series LEFT JOIN series_ref ON series.uid = series_ref.series_uid"],
			where={"series.uid":args["id"]}
		)
		if len(seriedb) < 1 or args["id"] != seriedb[0]["uid"] or args["provider"] not in self.base.getInfo("provider"):
			status = "Not valid id/provider or not added"
			self.logged("Not valid id/provider or not added")
			return {"status":status}

		progressInfo = {
			"ext_id": args["id"],
			"name": seriedb[0]["name"] if seriedb[0]["forcename"]==None or seriedb[0]["forcename"]=="" else seriedb[0]["forcename"],
			"parent_uid": seriedb[0]["uid"],
			"provider": seriedb[0]["plugin"],
			"type": "info",
			"status": "downloading",
			"statusText": "getting serie info",
			"progress": "0",
			"subprogress": "100"
		}
		self.progress.updatelist(progressInfo)
		igGroup = {g["uid"] for g in self.base.queryDB(select=["uid"],table=["tgroup"],where={"ignore":"1"})}
		fkGroup = {g["uid"] for g in self.base.queryDB(select=["tgroup.uid AS uid"],table=["tgroup LEFT JOIN tgroup_ref ON tgroup_ref.tgroup_uid=tgroup.uid"],where={"tgroup_ref.fake":"1"})}
		location = settings["saveHDir"] if seriedb[0]["h"] else settings["saveDir"]
		format = settings["hSaveName"] if seriedb[0]["h"] else settings["saveName"]
		mod = Plugins(logged=self.logged)
		mod.loadModule(args["provider"])
		dataSerie = mod.getSeriesInfo(seriedb[0]["ext_id"])
		manga = []
		mangaVol = {}
		progressInfo.update({
			"name": dataSerie["serie"],
			"subprogress": "100",
			"progress": "20",
			"statusText": "getting chapter list",
		})
		self.progress.updatelist(progressInfo)
		allChapter = mod.getChapterList(seriedb[0]["ext_id"])

		for i,chp in enumerate(allChapter, start=1):
			progressInfo.update({
				"statusText": f"parsing chapter info ({i+1}/{len(allChapter)})",
				"subprogress": str(round((i/len(allChapter))*100,2)),
				"progress": str(round(((i/len(allChapter))*40)+60,2)),
			})
			self.progress.updatelist(progressInfo)
			data = {}
			data["id"] = chp["id"]
			data["serie_id"] = dataSerie["id"]
			data["serie"] = dataSerie["serie"]
			data["volume"] = chp["volume"]
			data["chapter"] = chp["chapter"]
			data["title"] = chp["title"]
			data["lang_short"] = chp["lang_short"]
			data["group"] = chp["group"]
			data["groupid"] = chp["groupid"]

			group = chp["group_combid"]
			groupDB = [gdb["ext_id"] for gdb in self.base.queryDB(select=["tgroup.uid AS uid","tgroup_ref.ext_id AS ext_id"],table=["tgroup LEFT JOIN tgroup_ref ON tgroup_ref.tgroup_uid = tgroup.uid"],where={"tgroup_ref.ext_id":[g["id"] for g in group]},whereopt="or")]
			for g in group:
				if g["id"] not in groupDB:
					uid = self.base.getUUID()
					self.base.insereplaceDB(table=["tgroup"],values={"uid":uid, "name":g["name"], "ignore":"0"})
					self.base.insereplaceDB(table=["tgroup_ref"],values={"ext_id":g["id"],"tgroup_uid":uid, "plugin":args["provider"], "fake":g["fake"], "deleted":"0"})
					fkGroup.add(uid) if g["fake"] == "1" else None
			if not set(data["groupid"].split(",")).isdisjoint(igGroup):
				self.logged(f"Ignore chapter {data["chapter"]} from {data["group"]} (ignore)")
				continue
			if settings["ignoreFake"] == "yes" and not set(data["groupid"].split(",")).isdisjoint(fkGroup):
				self.logged(f"Ignore chapter {data["chapter"]} from {data["group"]} (fake/official)")
				continue
			r = location + format
			if data["volume"] not in mangaVol:
				mangaVol[data["volume"]] = []
			mangaVol[data["volume"]].append({"path":r,"data":data})

		mangaVol = dict(sorted(mangaVol.items(), key=lambda item: (item[0] is None, natsort(item[0] or ''))))
		for k,v in mangaVol.items():
			mangaVol[k] = sorted(v, key=lambda x: natsort(x["data"]["chapter"]))
			for p in mangaVol[k]:
				chp = self.base.queryDB(select=["chapter_ref.ext_id AS ext_id","chapter.got AS got","chapter.uid AS uid"],table=["chapter_ref LEFT JOIN chapter ON chapter_ref.chapter_uid=chapter.uid"],where={"ext_id":p["data"]["id"]})
				if len(chp) > 0 and p["data"]["id"] == chp[0]["ext_id"] and chp[0]["got"] == True:
					p["data"]["downloaded"] = True
				elif len(chp) > 0 and p["data"]["id"] == chp[0]["ext_id"] and chp[0]["got"] == False:
					p["data"]["downloaded"] = False
					if args["toqueue"] == "yes":
						self.addChapterToQueue({"chapteruid":chp[0]["uid"]})
				else:
					p["data"]["downloaded"] = False
					uid = self.base.getUUID()
					tuid = str(uuid.NIL)
					if "groupid" in p["data"]:
						tdb = [gdb["uid"] for gdb in self.base.queryDB(select=["tgroup_uid AS uid"],table=["tgroup_ref"],where={"tgroup_ref.ext_id":p["data"]["groupid"]})]
						if len(tdb) > 0:
							tuid = tdb[0]

					cval = {
						"uid":uid,
						"series_uid":seriedb[0]["uid"],
						"title":p["data"]["title"] if p["data"]["title"] is not None else "",
						"volume":p["data"]["volume"] if p["data"]["volume"] is not None else "",
						"chapter":p["data"]["chapter"],
						"language":p["data"]["lang_short"],
						"time":datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
						"got":"0"
                    }
					self.base.insereplaceDB(table=["chapter"], values=cval)
					cfval = {
						"plugin":args["provider"],
						"ext_id":p["data"]["id"],
						"chapter_uid":uid
					}
					self.base.insereplaceDB(table=["chapter_ref"], values=cfval)
					ctval = {
						"chapter_uid":uid,
						"tgroup_uid":tuid
					}
					self.base.insereplaceDB(table=["chapter_tgroup"], values=ctval)
					if args["toqueue"] == "yes":
						progressInfoChapter = progressInfo.copy()
						progressInfoChapter.update({
							"id": p["data"]["id"],
							"type": "chapter",
							"status": "pending",
							"statusText": f"pending to download chapter {p["data"]["chapter"]}",
							"subprogress": "0",
							"progress": "0",
						})
						self.progress.updatelist(progressInfoChapter)
				manga.append(p)
		progressInfo.update({
			"status": "done",
			"statusText": "get all chapter info success",
			"subprogress": "100",
			"progress": "100",
		})
		self.progress.updatelist(progressInfo)
		status = "get all chapter info success"
		return {"status":status}

	def setSettings(self,value,user=True):
		settingsList = json.loads(value)
		settingsUser = [k["key"] for k in self.base.queryDB(select=["key"],table=["settings"],where={"user":"1"})]
		for setting in settingsList:
			if user == False:
				self.base.updateDB(table=["settings"], values={"value":setting["value"]}, where={"key":setting["id"]})
			else:
				if setting["id"] in settingsUser:
					self.base.updateDB(table=["settings"], values={"value":setting["value"]}, where={"key":setting["id"]})
				else:
					self.base.initInfo(["settings"],True)
					self.logged("Cannot save setting \""+setting["id"]+"\": Not allow")
					return {"status":"Cannot save setting \""+setting["id"]+"\": Not allow"}
		self.base.initInfo(["settings"],True)

		return {"status":"Saved settings"}

	def downloadAllChapter(self,args):
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"id", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args = checkInput["data"]["normal"]
		status = ""

		mangadb = self.base.queryDB(select=["id","title","got"],table=["chapter"],where={"series":args["id"]})
		seriedb = self.base.queryDB(select=["id","name","forcename","plugin","h"],table=["series"],where={"id":args["id"],"plugin":args["provider"]})
		if len(seriedb) > 0:
			for manga in mangadb:
				if manga["got"] == False:
					progressInfo = {
						"id": args["id"],
						"name": seriedb[0]["name"] if seriedb[0]["forcename"]==None or seriedb[0]["forcename"]=="" else seriedb[0]["forcename"],
						"parent": seriedb[0]["id"],
						"provider": seriedb[0]["plugin"],
						"type": "download",
						"status": "pending",
						"statusText": f"pending to download chapter {manga["title"]}",
						"progress": "0",
						"subprogress": "0"
					}
					self.progress.updatelist(progressInfo)
			self.processQueue()

			return {"status":status}
		else:
			status = "Not valid id/provider"
			self.logged("Not valid id/provider")
			return {"status":status}

	def getAllSeriesChapter(self):
		series = self.base.queryDB(select=["id","name","plugin"],table=["series"])
		for s in series:
			if s["plugin"] in self.base.getInfo("provider"):
				self.getChapterList({"id":s["id"],"provider":s["plugin"]})
		return {"status":"check all series chapters completed"}

	def clearCache(self):
		self.logged("Clearing request cache")
		self.base.requestGet.cache_clear()
		return {"status":"Cleared request cache"}

	def clearQueue(self):
		self.logged("Clearing queue")
		progres:Progress = self.base.getInfo("progress")
		progres.clear()
		self.base.deleteDB(table=["queue"],where={"status":["pending","downloading","done"]},whereopt="or")
		return {"status":"Cleared queue"}

	def clearDoneQueue(self):
		self.logged("Clearing done queue")
		progres:Progress = self.base.getInfo("progress")
		progres.clearDone()
		self.base.deleteDB(table=["queue"],where={"status":"done"})
		return {"status":"Cleared done queue"}

	def processQueue(self,failed=False):
		if not self.base.dbLock("queueprocess") or self.base.getInfo("runningQueue"):
			self.logged("Queue process already running in another instance, skipping...")
			return {"status":"Queue process already running in another instance"}
		self.base.setQueueStop(False)

		def heartbeat():
			import time
			while self.base.getInfo("runningQueue"):
				self.base.updateDB(values={"timestamp":datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, table=["locks"], where={"id":"queueprocess", "type":"queue", "pid":os.getpid()})
				time.sleep(300)

		try:
			self.base.setInfo("runningQueue", True)
			hbt = threading.Thread(target=heartbeat, daemon=True)
			hbt.start()
			self.logged("Starting queue process...")
			qAll = False
			queued = self.base.queryDB(select=["id","parent","type","status","statusText","plugin"],table=["queue"], where={"status":"pending" if not failed else "failed"})

			while qAll != True:
				for q in queued:
					if self.base.isQueueStop():
						self.logged("Queue process stopped by external signal")
						qAll = True
						break

					if q["type"] == "chapter":
						self.downloadChapter({"id":q["id"], "serie":q["parent"], "provider":q["plugin"]})
					elif q["type"] == "serieinfo":
						self.updateSerie({"id":q["id"], "provider":q["plugin"]})
					elif q["type"] == "cover":
						self.updateCover({"id":q["id"], "provider":q["plugin"]})

				queued = self.base.queryDB(select=["id","parent","type","status","statusText","plugin"],table=["queue"], where={"status":"pending" if not failed else "failed"})
				if len(queued)<1:
					qAll = True

			self.base.setInfo("runningQueue", False)
			self.base.setQueueStop(False)
			self.base.dbUnlock("queueprocess")
			self.logged("Queue process complete")
			return {"status":"Queue process complete"}
		except Exception as e:
			self.base.setInfo("runningQueue", False)
			self.base.setQueueStop(False)
			self.base.dbUnlock("queueprocess")
			self.logged(f"Error processing queue: {str(e)}")
			return {"status":f"Error processing queue: {str(e)}"}

	def deleteChapter(self,args:dict):
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"chapteruid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		chapterList = checkInput["data"]["normal"]["chapteruid"]
		chapterdb = self.base.queryDB(
			select=["uid","title"],
			table=["chapter"],
			where={"uid":chapterList}
		)
		for c in chapterdb:
			uid = c["uid"]
			self.base.deleteDB(
				table=["chapter"],
				where={"uid":uid}
			)
			self.base.deleteDB(
				table=["chapter_ref"],
				where={"chapter_uid":uid}
			)
			self.base.deleteDB(
				table=["chapter_tgroup"],
				where={"chapter_uid":uid}
			)
			self.logged(f"deleted {c["title"]+" "+uid if c["title"] != "" else uid}")

	def deleteSeries(self,args:dict):
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"seriesuid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		seriesList = checkInput["data"]["normal"]["seriesuid"]
		seriesdb = self.base.queryDB(
			select=["uid","name"],
			table=["series"],
			where={"uid":seriesList}
		)
		for s in seriesdb:
			uid = s["uid"]
			chapterdb = self.base.queryDB(
				select=["uid"],
				table=["chapter"],
				where={"series_uid":uid}
			)
			for c in chapterdb:	
				self.deleteChapter({"chapteruid":c["uid"]})
			self.base.deleteDB(
				table=["series_author"],
				where={"series_uid":uid}
			)
			self.base.deleteDB(
				table=["series_ref"],
				where={"series_uid":uid}
			)
			self.base.deleteDB(
				table=["series"],
				where={"uid":uid}
			)
			self.logged(f"deleted {s["name"]+" "+uid if s["name"] != "" else uid}")

	def addChapterToQueue(self,args:dict):
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"chapteruid", "type":str, "req":True},
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		chapteruid=checkInput["data"]["normal"]["chapteruid"]

		status=""
		chapterdb = self.base.queryDB(
			select=["uid","series_uid","title","chapter","volume","language","chapter_ref.plugin AS plugin","chapter_ref.ext_id AS ext_id"],
			table=["chapter" " LEFT JOIN chapter_ref ON chapter_ref.chapter_uid=chapter.uid"],
			where={"uid":chapteruid}
		)
		if len(chapterdb)>0:
			for cdb in chapterdb:
				seriesdb = self.base.queryDB(
					select=["uid","name","forcename","h"],
					table=["series"],
					where={"uid":cdb["series_uid"]}
				)
				if len(seriesdb)>0:
					sdb = seriesdb[0]
					chapteruid = cdb["uid"]
					seriesuid = sdb["uid"]
					if cdb["plugin"] in self.base.getInfo("provider"):
						progressInfoChapter = {
							"ext_id": cdb["ext_id"],
							"name": sdb["name"] if sdb["forcename"]==None or sdb["forcename"]=="" else sdb["forcename"],
							"parent": seriesuid,
							"provider": cdb["plugin"],
							"type": "chapter",
							"status": "pending",
							"statusText": f"pending to download chapter {cdb["chapter"]}",
							"progress": "0",
							"subprogress": "0"
						}
						self.progress.updatelist(progressInfoChapter)
						status = f"added chapter {cdb["chapter"]} to queue"
					else:
						status = "chapter have non valid provider "+cdb["plugin"]
						self.logged(status)
				else:
					status = "not found series "+cdb["series_uid"]
					self.logged(status)
		else:
			status = "not found chapter "+chapteruid
			self.logged(status)
		return {"status":status}

class View:
	def __init__(self, logged:Log|Callable|None = None) -> None:
		self.logged = logged if logged is not None else Base().logged
		self.base = Base(self.logged)

	def knownSeries(self) -> list:
		out = []
		seriedb = self.base.queryDB(
			select=["series.uid AS serieid", "series.name AS name", "series.forcename AS forcename", "series.h AS h", "series_ref.plugin AS plugin"],
			table=["series LEFT JOIN series_ref ON series_ref.series_uid = series.uid"],
			where=({} if Base().getInfo("settings")["showH"] == "yes" else {"h":False})
		)
		authordb = self.base.queryDB(
			select=["series_author.series_uid AS serieid", "author.name AS author", "series_author.role AS role"],
			table=["series_author LEFT JOIN author ON author.uid = series_author.author_uid"]
		)
		authors = {}
		for a in authordb:
			if a["serieid"] not in authors:
				authors[a["serieid"]] = {}
			if a["role"] not in authors[a["serieid"]]:
				authors[a["serieid"]][a["role"]] = []
			if a["author"] not in authors[a["serieid"]][a["role"]]:
				authors[a["serieid"]][a["role"]].append(a["author"])

		for s in seriedb:
			out.append({
				"serieid": s["serieid"],
				"name": s["forcename"] if s["forcename"] != None and s["forcename"] != "" else s["name"],
				"authors": ", ".join(authors[s["serieid"]]["author"] if s["serieid"] in authors and "author" in authors[s["serieid"]] else ["Unknown"]),
				"artists": ", ".join(authors[s["serieid"]]["artist"] if s["serieid"] in authors and "artist" in authors[s["serieid"]] else ["Unknown"]),
				"h": s["h"],
				"provider": s["plugin"]
			})

		return out

	def knownSeriesChapter(self, args:dict) -> list:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"seriesid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		out = []
		chapterdb = self.base.queryDB(
            select=[
                "chapter.uid AS chapterid",
                "chapter.series_uid AS serieid",
                "chapter.title AS name",
                "chapter.chapter AS chapter",
                "chapter.volume AS volume",
                "chapter.got AS dl",
                "chapter.time AS time",
                "chapter_ref.plugin AS plugin",
                "tgroup.uid AS tgroupid",
                "tgroup.name AS tgroup",
            ],
            table=[
                "chapter "
                "LEFT JOIN chapter_ref ON chapter_ref.chapter_uid = chapter.uid "
                "LEFT JOIN chapter_tgroup ON chapter_tgroup.chapter_uid = chapter.uid "
                "LEFT JOIN tgroup ON tgroup.uid = chapter_tgroup.tgroup_uid"
            ],
            where={"chapter.series_uid": args["seriesid"]}
        )
		for d in chapterdb:
			out.append({"serieid": d["serieid"], "chapterid": d["chapterid"], "name": d["name"], "chapter": d["chapter"], "volume": d["volume"], "saved": "true" if d["dl"]==1 else "false" , "tgroupid": d["tgroupid"], "tgroup": d["tgroup"] if d["tgroup"]!=None else "", "check": d["time"], "provider": d["plugin"]})
		return out

	def knownGroups(self) -> list:
		out = []
		for data in self.base.queryDB(select=["uid","name","ignore","fake","tgroup_ref.deleted AS deleted"],table=["tgroup LEFT JOIN tgroup_ref ON tgroup_ref.tgroup_uid = tgroup.uid"]):
			out.append({"tgroupid": data["uid"], "name": data["name"], "ignore": data["ignore"] if data["ignore"] == 1 else 0, "fake": data["fake"] if data["fake"] == 1 else 0, "deleted": data["deleted"] if data["deleted"] == 1 else 0})

		return out

	def getCover(self, args:dict) -> bytes:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":False, "def":False},
				{"var":"id", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		seriesdb = self.base.queryDB(select=["uid"],table=["series"],where={"uid":args["id"]})
		if len(seriesdb)>0:
			img = self.base.queryDB(select=["image"],table=["series"],where={"uid":args["id"]})
			if len(img) > 0:
				return img[0]["image"]
			else:
				db = self.base.queryDB(select=["series_ref.plugin AS plugin" "series_ref.ext_id AS ext_id"],table=["series LEFT JOIN series_ref ON series.uid=series_ref.series_uid"],where={"uid":args["id"]})
				if len(img) > 0:
					mod = Plugins(self.logged)
					mod.loadModule(db[0]["plugin"], logged=self.logged)
					return mod.getSeriesInfo(db[0]["ext_id"])["cover"]
				else:
					return self.getAppBG({"color":"#000000","type":"color"})
		elif args["provider"] in self.base.getInfo("provider") and args["id"] != "undefined":
			mod = Plugins(self.logged)
			mod.loadModule(args["provider"], logged=self.logged)
			return mod.getSeriesInfo(args["id"])["cover"]
		else:
			return self.getAppBG({"color":"#000000","type":"color"})

	def getAppBG(self, args:dict={}) -> bytes:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"id", "type":str, "req":False, "def":None},
				{"var":"color", "type":str, "req":False, "def":None},
				{"var":"type", "type":str, "req":False, "def":None}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		settings = self.base.getInfo("settings")
		color = (0,0,0)
		if isinstance(args["color"],str) and args["color"].startswith("#") and len(args["color"])==6:
			color = tuple(int(args["color"].lstrip('#')[i:i+2], 16) for i in (0, 2, 4))
		elif isinstance(settings["appBGColor"],str) and settings["appBGColor"].startswith("#") and len(settings["appBGColor"])==6:
			color = tuple(int(settings["appBGColor"].lstrip('#')[i:i+2], 16) for i in (0, 2, 4))
		rtype = args["type"] if args["type"]=="cover" or args["type"]=="color" else settings["appBGType"]
		if rtype == "cover":
			seriedb = self.base.queryDB(select=["series.uid AS uid","series_ref.plugin AS plugin"],table=["series LEFT JOIN series_ref ON series_ref.series_uid = series.uid"],where={"uid":settings["appBGCover"]})
			seriedba = self.base.queryDB(select=["series.uid AS uid","series_ref.plugin AS plugin"],table=["series LEFT JOIN series_ref ON series_ref.series_uid = series.uid"],where={"uid":args["id"]})
			if seriedba and args["id"] == seriedba[0]["uid"]:
				return self.getCover({"id":seriedba[0]["uid"],"provider":seriedba[0]["plugin"]})
			elif seriedb and settings["appBGCover"] == seriedb[0]["uid"]:
				return self.getCover({"id":seriedb[0]["uid"],"provider":seriedb[0]["plugin"]})
		elif rtype == "color":
			import zlib, struct
			ihdr = b'IHDR' + struct.pack('!IIBBBBB', 1, 1, 8, 2, 0, 0, 0)
			ihdr = struct.pack('!I', len(ihdr) - 4) + ihdr + struct.pack('!I', zlib.crc32(ihdr) & 0xffffffff)
			raw = b'\x00' + bytes(color)
			comp = zlib.compress(raw)
			idat = b'IDAT' + comp
			idat = struct.pack('!I', len(comp)) + idat + struct.pack('!I', zlib.crc32(idat) & 0xffffffff)
			iend = struct.pack('!I', 0) + b'IEND' + struct.pack('!I', zlib.crc32(b'IEND') & 0xffffffff)
			return b'\x89PNG\r\n\x1a\n' + ihdr + idat + iend
		return self.getAppBG({"color":"#000000", "type":"color"})

	def searchSerie(self, args:dict) -> list:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"value", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]
		if args["provider"] in self.base.getInfo("provider"):
			mod = Plugins(self.logged)
			mod.loadModule(args["provider"], logged=self.logged)
			return mod.search(args["value"])
		else:
			self.logged("cannot search serie: invalid provider")
			return []

	def getSerieInfo(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"provider", "type":str, "req":True},
				{"var":"id", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]
		if args["provider"] in self.base.getInfo("provider"):
			mod = Plugins(self.logged)
			mod.loadModule(args["provider"], logged=self.logged)
			return mod.getSeriesInfo(args["value"])
		else:
			self.logged("cannot search serie: invalid provider")
			return {}

	def getSettings(self) -> list:
		data = self.base.queryDB(select=["key","name","value","value","possible"],table=["settings"],where={"user":"1"})
		re = []
		for d in data:
			re.append({"id": d["key"], "name": d["name"], "value": d["value"], "possible": d["possible"]})
		return re
