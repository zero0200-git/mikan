import re
from src.checkarg import checkArg
from src.Plugin import Plugin

class mangadex(Plugin):
	name = "mangadex"
	def __init__(self):
		self.url = {
			"url": "https://www.mangadex.org",
			"api": "https://api.mangadex.org",
			"image": "https://uploads.mangadex.org",
			"report": "https://api.mangadex.network/report",
			"infoq": "includes[]=manga,cover_art,author,artist,tag,creator",
			"searchqd": {'includes[]':['cover_art,author'], 'order[relevance]':['desc'], 'contentRating[]':['safe','suggestive','erotica','pornographic']},
		}

	def search(self,keyword:str):
		checkInput = checkArg({
			"input":{"keyword":keyword},
			"context":[{"var":"keyword", "type":str, "req":True}]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])

		out = []
		query = self.url["searchqd"]
		query["title"] = [keyword]
		data = self._request(rtype="get",url=f"{self.url["api"]}/manga",arg=query)["json"]["data"]
		for d in data:
			author = []
			artist = []
			data = {"serieid":d["id"], "name":"", "authorid":"", "author":"", "artistid":"", "artist":"", "provider":self.name}
			for t in d["attributes"]["title"]:
				data["name"] = d["attributes"]["title"][t]
			for a in d["relationships"]:
				if a["type"] == "author":
					author.append(a["id"])
				if a["type"] == "artist":
					artist.append(a["id"])
			authordb = {a: str(self._getAuthorName(a)) for a in author}
			artistdb = {a: str(self._getAuthorName(a)) for a in artist}
			data["authorid"] = ", ".join(author)
			data["author"] = ", ".join([authordb[a] if a in authordb else "Unknown" for a in author])
			data["artistid"] = ", ".join(artist)
			data["artist"] = ", ".join([artistdb[a] if a in artistdb else "Unknown" for a in artist])
			out.append(data)
		return out

	def getSeriesInfo(self,serieid:str):
		checkInput = checkArg({
			"input":{"id":serieid},
			"context":[{"var":"id", "type":str, "req":True}]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])

		out = super().getSeriesInfo(serieid)
		r = self._request(rtype="get",url=f"{self.url["api"]}/manga/{serieid}?{self.url["infoq"]}")
		manga = r["json"]["data"]
		out["provider"] = self.name
		out["id"] = serieid
		out["lastUpdate"] = re.sub(r'([+-]\d{2}:\d{2})$','',manga["attributes"]["updatedAt"].replace("T"," "))
		out["author"] = []
		out["artist"] = []
		out["serie_original"] = next(iter(manga["attributes"]["title"].values()))
		out["serie"] = out["serie_original"]
		out["serie_force"] = ""
		fname = self._getSeriesName(serieid)
		if fname:
			out["serie"] = fname["name"]
			out["serie_force"] = fname["forcename"]

		for req in manga["relationships"]:
			if req["type"] == "author":
				out["author"].append(req["id"])
			elif req["type"] == "artist":
				out["artist"].append(req["id"])
			elif req["type"] == "cover_art":
				out["cover_id"] = req["id"]
		out["author_string"] = ",".join(out["author"])
		out["artist_string"] = ",".join(out["artist"])

		r = self._request(rtype="get",url=f"{self.url["api"]}/cover/{out["cover_id"]}")
		out["cover_full_name"] = r["json"]["data"]["attributes"]["fileName"]
		out["cover_name"] = out["cover_full_name"].split(".")[0]
		out["cover_extension"] = "."+out["cover_full_name"].split(".")[1]

		r = self._request(rtype="get",url=f"{self.url["image"]}/covers/{serieid}/{out["cover_full_name"]}")
		out["cover"] = r["data"]
		return out

	def getChapterList(self,serieid:str):
		checkInput = checkArg({
			"input":{"id":serieid},
			"context":[{"var":"id", "type":str, "req":True}]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])

		alchp = False
		alchpoffset = 0
		alchplimit = 100
		alchptotal = 0
		allChapter = []
		lang = self._getSelectChapterLanguage()

		query = {"limit":[alchplimit], "offset":[alchpoffset], "includes[]":["scanlation_group"], "contentRating[]":["safe","suggestive","erotica","pornographic"]}
		if len(lang) > 0: query["translatedLanguage[]"] = lang

		while alchp == False:
			query["offset"] = [alchpoffset]
			r = self._rateLimitRequest(rtype="get",url=f"{self.url["api"]}/manga/{serieid}/feed",arg=query,limithead=True,limitname="chapter",limitnum=60,limittime=60)
			chpdata = r["json"]
			alchptotal = int(chpdata["total"]) if "total" in chpdata else 0
			allChapter.extend([{
					"id": chp['id'], 
					"volume": chp["attributes"]["volume"], 
					"chapter": chp["attributes"]["chapter"], 
					"title": chp["attributes"]["title"], 
					"lang_short": chp["attributes"]["translatedLanguage"],
					"group": ",".join([g["attributes"]["name"] for g in chp["relationships"] if g["type"] == "scanlation_group"]),
					"groupid": ",".join([g["id"] for g in chp["relationships"] if g["type"] == "scanlation_group"]),
					"group_combid": [{"id":g["id"],"name":g["attributes"]["name"],"fake":"1" if g["attributes"]["official"] else "0"} for g in chp["relationships"] if g["type"] == "scanlation_group"]
				} for chp in chpdata["data"]])
			if len(allChapter) >= alchptotal:
				alchp = True
			else:
				alchpoffset=alchplimit+alchpoffset
		return allChapter

	def getAuthorInfo(self,authorid:str):
		checkInput = checkArg({
			"input":{"id":authorid},
			"context":[{"var":"id", "type":str, "req":True}]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		args=checkInput["data"]["normal"]

		out = super().getAuthorInfo(authorid)
		out["provider"] = self.name
		out["id"] = args["id"]
		authordb = self._getAuthorName(args["id"])
		if authordb != None:
			out["name"] = authordb
			out["status"] = 200
		else:
			r = self._request(rtype="get",url=f"{self.url["api"]}/author/{args["id"]}")
			out["status"] = r["status"]
			if r["status"] == 200:
				data = r["json"]["data"]
				out["name"] = data["attributes"]["name"]
			else:
				out["name"] = ""
				self._logged(f"[getAuthorInfo] not ok: {r['status']}")
		return out

	def getChapterImg(self,chapterid:str):
		checkInput = checkArg({
			"input":{"id":chapterid},
			"context":[{"var":"id", "type":str, "req":True}]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])

		imgGet = False
		imgList = []
		while imgGet == False:
			r = self._rateLimitRequest(rtype="get",url=f"{self.url["api"]}/at-home/server/{chapterid}",limithead=True,limitname="athome",limitnum=40,limittime=60)
			if r["status"] != 200:
				self._logged(f"Get chapter {chapterid} images failed. ({r["status"]})")
				return []
			if "chapter" not in r["json"]:
				self._logged(f"Get chapter {chapterid} images failed. (no data)")
				return []
			chp = r["json"]
			for page,nameext in enumerate(chp["chapter"]["data"], start=1):
				name, ext = nameext.rsplit(".", 1)
				imgList.append({
					"page": page,
					"url": f"{chp["baseUrl"]}/data/{chp["chapter"]["hash"]}/{nameext}",
					"name": name,
					"extension": "."+ext
				})
			imgGet = True
		return imgList

	def getSeriesExternalLink(self, serieid: str) -> str:
		return self.url["web"] + "/title/" + serieid