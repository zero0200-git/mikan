from src.PluginTemplate import PluginTemplate
from src.checkarg import checkArg
from src.base import Base

class Plugin(PluginTemplate):
	def _getName(self):
		return self.name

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

	def _getAuthorName(self, args:dict) -> str:
		checkInput = checkArg({
			"input":args,
			"context":[
				{"var":"authorid", "type":str, "req":True}
			]
		})
		if checkInput["status"]=="failed": raise Exception(checkInput["data"]["msg"])
		input=checkInput["data"]["normal"]

		authordb = Base().queryDB(
			select=["author.name AS name"],
			table=["author_ref LEFT JOIN author ON author.uid=author_ref.author_uid"],
			where={"author_ref.ext_id":input["authorid"], "author_ref.plugin":self.name}
		)
		out = "Unknown"
		if len(authordb)>0: out = authordb[0]["name"]
		return out

	def _getSeriesName(self, args:dict) -> dict:
		checkInput = checkArg({
			"input":args,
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