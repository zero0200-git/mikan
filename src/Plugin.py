import time
import threading
from email.utils import parsedate_to_datetime
from typing import Any
import urllib.parse
import urllib.error

from src.PluginTemplate import PluginTemplate
from src.checkarg import checkArg
from src.base import Base

class Plugin(PluginTemplate):
	_rateLimitList = {}
	_rateLimitLock = threading.Condition()

	def _getName(self):
		return self.name
	def _logged(self,value):
		Base().logged(value)

	def _checkAuthor(self, args:dict) -> bool:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"authorid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		input=checkInput["data"]["normal"]

		authordb = Base().queryDB(
			select=["author_ref.ext_id"],
			table=["author LEFT JOIN author_ref ON author.author_uid=author_ref.uid"],
			where={"author_ref.ext_id":input["authorid"], "author_ref.plugin":self.name}
		)
		out = False
		if len(authordb)>0: out = True
		return out

	def _getAuthorName(self, authorid:str) -> str | None:
		checkInput = checkArg({
			"input":{"authorid":authorid},
			"context":[
				{"var":"authorid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])

		authordb = Base().queryDB(
			select=["author.name AS name"],
			table=["author_ref LEFT JOIN author ON author.uid=author_ref.author_uid"],
			where={"author_ref.ext_id":authorid, "author_ref.plugin":self.name}
		)
		out = None
		if len(authordb)>0: out = authordb[0]["name"]
		return out

	def _getSeriesName(self, seriesid) -> dict:
		checkInput = checkArg({
			"input":{"seriesid":seriesid},
			"context":[
				{"var":"seriesid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		input=checkInput["data"]["normal"]

		seriesdb = Base().queryDB(
			select=["series.name AS name","series.forcename AS forcename"],
			table=["series_ref LEFT JOIN series ON series.uid = series_ref.series_uid"],
			where={"series_ref.ext_id":input["seriesid"], "series_ref.plugin":self.name}
		)
		out = {"name":"","forcename":"","originalName":""}
		if len(seriesdb)>0:
			out["name"] = seriesdb[0]["name"]
			out["originalName"] = seriesdb[0]["name"]
			out["forcename"] = seriesdb[0]["forcename"]
			if seriesdb[0]["forcename"] != None and seriesdb[0]["forcename"] != "":
				out["name"] = seriesdb[0]["forcename"]
		return out

	def _getSelectTitleLanguage(self) -> list:
		settings = Base().getInfo("settings")
		langstr :str= settings["titleLanguages"]
		lang = [l.strip() for l in langstr.split(",") if l.strip()]
		return lang

	def _getSelectChapterLanguage(self) -> list:
		settings = Base().getInfo("settings")
		langstr :str= settings["languages"]
		lang = [l.strip() for l in langstr.split(",") if l.strip()]
		return lang

	def _request(self,url,rtype,arg:dict|None=None) -> Any:
		if arg is None:
			arg = {}
		checkInput = checkArg({
			"input":{"url":url,"rtype":rtype,"arg":arg},
			"context":[
				{"var":"url", "type":str, "req":True},
				{"var":"rtype", "type":str, "req":True},
				{"var":"arg", "type":dict, "req":False},
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		input=checkInput["data"]["normal"]

		if input["rtype"] == "get":
			if input["arg"] != None:
				return Base().requestGet(urllib.parse.urlparse(input["url"])._replace(query=urllib.parse.urlencode(input["arg"],doseq=True)).geturl())
			else:
				return Base().requestGet(input["url"])
		elif input["rtype"] == "post":
			if input["arg"] != None:
				return Base().requestPost(urllib.parse.urlparse(input["url"]).geturl(), data=input["arg"])
			else:
				return Base().requestPost(input["url"])
		else:
			raise Exception("Unknown request type")

	def _rateLimitRequest(self,limitname,limitnum=5,limittime=60,limithead=False,url="",rtype="get",arg=None,_retry=0):
		def decreaseRateLimitCount(limitname):
			with Plugin._rateLimitLock:
				limit = Plugin._rateLimitList.get(limitname)
				if limit is not None:
					limit["count"] = max(0, limit["count"] - 1)
					Plugin._rateLimitLock.notify_all()

		if arg is None:
			arg = {}
		checkInput = checkArg({
			"input":{"limitname":limitname,"limitnum":limitnum,"limittime":limittime,"limithead":limithead,"url":url,"rtype":rtype,"arg":arg},
			"context":[
				{"var":"limitname", "type":str, "req":True},
				{"var":"limitnum", "type":int, "req":True, "def": 5},
				{"var":"limittime", "type":int, "req":True, "def": 60},
				{"var":"limithead", "type":bool, "req":True},
				{"var":"url", "type":str, "req":True},
				{"var":"rtype", "type":str, "req":True},
				{"var":"arg", "type":dict, "req":False},
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		input=checkInput["data"]["normal"]

		input["limitname"] = f"{self._getName()}.{input["limitname"]}"
		lname = input["limitname"]

		if input["limitnum"] <= 0:
			raise ValueError("limitnum must be greater than zero")
		if input["limittime"] <= 0:
			raise ValueError("limittime must be greater than zero")

		with Plugin._rateLimitLock:
			if not isinstance(Plugin._rateLimitList, dict):
				Plugin._rateLimitList = {}
			limit = Plugin._rateLimitList.setdefault(lname, {
				"name": lname,
				"limit": input["limitnum"],
				"time": input["limittime"],
				"count": 0,
				"next": 0
			})
			limit["limit"] = input["limitnum"]
			limit["time"] = input["limittime"]
			while True:
				wait = limit["next"] - time.time()
				if limit["count"] < limit["limit"] and wait <= 0:
					break
				Plugin._rateLimitLock.wait(timeout=wait if wait > 0 else None)
			limit["count"] += 1
			timer = threading.Timer(input["limittime"], decreaseRateLimitCount, args=(lname,))
			timer.daemon = True
			timer.start()

		try:
			r = self._request(input["url"], input["rtype"], input["arg"])
		except (urllib.error.URLError, TimeoutError, ConnectionError):
			if _retry < 3:
				time.sleep(2 ** _retry)
				return self._rateLimitRequest(limitname, limitnum, limittime, limithead, url, rtype, arg, _retry + 1)
			raise
		headers = {str(key).lower(): value for key, value in r.get("header", {}).items()}
		status = r.get("status")

		try:
			rateLimit = int(headers.get("x-ratelimit-limit", 1))
			rateLimitRem = int(headers.get("x-ratelimit-remaining", 1))
		except (TypeError, ValueError):
			rateLimit, rateLimitRem = 1, 1

		shouldWait = status == 429 or (input["limithead"] and ((rateLimit > 3 and rateLimitRem < 2) or (rateLimit <= 3 and rateLimitRem < 1)))
		if shouldWait:
			nextRequest = time.time() + input["limittime"]
			retryAfter = headers.get("x-ratelimit-retry-after")
			if retryAfter is not None:
				try:
					retryAt = float(retryAfter)
					now = time.time()
					nextRequest = retryAt if retryAt > now else now + max(0, retryAt)
				except (TypeError, ValueError):
					pass
			elif "retry-after" in headers:
				try:
					nextRequest = time.time() + float(headers["retry-after"])
				except (TypeError, ValueError):
					try:
						nextRequest = parsedate_to_datetime(headers["retry-after"]).timestamp()
					except (TypeError, ValueError, OverflowError):
						pass
			with Plugin._rateLimitLock:
				Plugin._rateLimitList[lname]["next"] = max(Plugin._rateLimitList[lname]["next"], nextRequest)
				Plugin._rateLimitLock.notify_all()

		if status == 429 and _retry < 3:
			return self._rateLimitRequest(limitname, limitnum, limittime, limithead, url, rtype, arg, _retry + 1)

		return r

	def _langMap(self, lang:str, type:int) -> str:
		CODES = {
			"english": "en",
			"japanese": "ja",
			"chinese": "zh",
			"korean": "ko",
			"french": "fr",
			"spanish": "es",
			"german": "de",
			"thai": "th",
		}
		NAMES = {short: full for full, short in CODES.items()}

		key = lang.strip().lower()
		full = NAMES.get(key, key)

		if full not in CODES:
			raise ValueError(f"Unknown language: {lang!r}")

		return CODES[full] if type > 1 else full

	def _getSeriesIdFromChapter(self, chapterid) -> str:
		checkInput = checkArg({
			"input":{"chapterid":chapterid},
			"context":[
				{"var":"chapterid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		input=checkInput["data"]["normal"]

		seriesdb = Base().queryDB(
			select=["series_ref.ext_id AS ext_id"],
			table=["chapter_ref LEFT JOIN chapter ON chapter.uid=chapter_ref.chapter_uid LEFT JOIN series_ref ON series_ref.series_uid=chapter.series_uid"],
			where={
				"chapter_ref.ext_id":input["chapterid"],
				"chapter_ref.plugin":self.name,
				"series_ref.plugin":self.name
			}
		)
		out = seriesdb[0]["ext_id"] if len(seriesdb) > 0 else ""
		return out
