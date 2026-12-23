"""Bounded spreadsheet reader and field mapping for sea resource intake."""
import csv
import io
import re
from pathlib import Path
from zipfile import ZipFile, BadZipFile

from defusedxml.ElementTree import iterparse
from openpyxl.utils.cell import coordinate_to_tuple
from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError

from app.schemas import sea
from app.schemas.spot_catalog import CatalogData
from app.services.spot_catalog import digest

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 200
MAX_COLS = 60
LABELS = dict(name="钓点名称", province="省份", city="城市", district="区县", role="地点角色",
              catalog_key="资料标识", sea_area="所属海域", latitude="纬度", longitude="经度", coordinate_crs="坐标系",
              accuracy="坐标精度", evidence="坐标依据", source_title="数据来源", source_url="来源链接",
              source_kind="来源类别", source_date="来源日期", methods="作钓方式", types="钓点类型",
              species="目标鱼种", depth_min_m="最小水深", depth_max_m="最大水深", terrain="地形",
              depth="水深", verification="核验状态", catalog_data="原始目录资料", water_type="原水体分类",
              fishing_status="原准入状态", publish_status="原发布状态", description="钓点介绍")
ALIASES = {"名称": "name", "location_type": "role", "target_species": "species", "verification_level": "verification",
           "所属省份": "province", "所属城市": "city", "所属区县": "district", "地点名称": "name",
           "经纬度精度": "accuracy", "信息核验状态": "verification"}
ROLES = {"地理区域": "region", "海岛": "island", "渔港": "port", "海洋牧场": "marine_ranch",
         "养殖区": "aquaculture", "实际作钓钓点": "fishing_spot", "登船位置": "boarding_site",
         "合法登船位置": "boarding_site"}
METHODS = dict(zip("船钓 岸钓 矶钓 筏钓 路亚 铁板 船底钓".split(), "boat shore rock raft lure jigging bottom".split()))
TYPES = dict(zip("近海礁石区 深水礁石区 沉船区 人工鱼礁 养殖区 海沟 防波堤 河口 海岛岸线 近海沙底区".split(),
                 "nearshore_reef deep_reef wreck artificial_reef aquaculture trench breakwater estuary island_coast sand".split()))


def spreadsheet(content, filename):
    if len(content) > MAX_BYTES:
        raise ValueError("每个文件最多 2 MiB")
    extension = Path(filename).suffix.lower()
    if extension == ".csv":
        try:
            cells = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
            return table(cells)
        except (UnicodeError, csv.Error) as exc:
            raise ValueError("CSV 须为 UTF-8 编码且各列引号配对") from exc
    if extension != ".xlsx":
        raise ValueError("请选择 CSV 或 XLSX 文件")
    try:
        with ZipFile(io.BytesIO(content)) as archive:
            parts = archive.infolist()
            if len(parts) > 128 or sum(p.file_size for p in parts) > 8*1024*1024:
                raise ValueError("工作簿解压后过大")
            for part in parts:
                if part.filename.startswith("xl/worksheets/") and part.filename.endswith(".xml"):
                    with archive.open(part) as xml:
                        for _, node in iterparse(xml, events=("end",)):
                            if node.tag.endswith("}c"):
                                r, c = coordinate_to_tuple(node.attrib["r"])
                                if not (1 <= r <= MAX_ROWS+1 and 1 <= c <= MAX_COLS):
                                    raise ValueError("工作表超出 200 行或 60 列，请拆分")
                            node.clear()
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
        try:
            if len(book.worksheets) != 1:
                raise ValueError("每次请选择一个工作表")
            sheet = book.worksheets[0]
            sheet.reset_dimensions()
            # Iterate explicit windows so incorrect XML dimensions cannot allocate a large grid.
            return table(([c.value for c in row] for row in sheet.iter_rows(max_row=MAX_ROWS+2, max_col=MAX_COLS+1)))
        finally:
            book.close()
    except (BadZipFile, InvalidFileException, DefusedXmlException, KeyError, SyntaxError, OSError, IndexError, TypeError, ValueError) as exc:
        if type(exc) is ValueError and str(exc) in {"工作簿解压后过大", "每次请选择一个工作表", "工作表超出 200 行或 60 列，请拆分", "文件需要表头和至少一行资料", "列名须唯一、完整且在 100 字以内"}:
            raise
        raise ValueError("无法读取工作簿，请重新导出 XLSX") from exc


def table(rows):
    headers = None
    result = []
    for line, cells in enumerate(rows, 1):
        values = [str(v).strip() if v is not None else "" for v in cells]
        while values and not values[-1]:
            values.pop()
        if not values:
            continue
        if line > MAX_ROWS+1 or len(values) > MAX_COLS or any(len(v) > 16000 for v in values):
            raise ValueError("每批限 200 行、60 列，单格限 16000 字")
        if headers is None:
            headers = values
            if not all(headers) or len(set(headers)) != len(headers) or any(len(h) > 100 for h in headers):
                raise ValueError("列名须唯一、完整且在 100 字以内")
        else:
            if len(values) > len(headers):
                raise ValueError(f"第 {line} 行超过表头列数")
            result.append((line, dict(zip(headers, values))))
    if not headers or not result:
        raise ValueError("文件需要表头和至少一行资料")
    return headers, result


def suggested(headers):
    names = {**{k: k for k in LABELS}, **{v: k for k, v in LABELS.items()}, **ALIASES}
    return {h: names[h] for h in headers if h in names}


def map_columns(headers, mapping):
    if set(mapping)-set(headers) or set(mapping.values())-set(LABELS):
        raise ValueError("映射中存在未知列")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("每个目标字段仅可映射一次")
    missing = {"name", "province", "city", "role"}-set(mapping.values())
    if missing:
        raise ValueError("需要映射" + "、".join(LABELS[k] for k in sorted(missing)))
    return mapping


def split(value):
    return [x.strip() for x in re.split(r"[,，、|;；]", value or "") if x.strip()]


def parse_row(row):
    if any(v.startswith("=") for k, v in row.items() if k != "catalog_data"):
        raise ValueError("请将公式转换为文本或数值")
    extra = CatalogData.model_validate_json(row["catalog_data"]) if row.get("catalog_data") else CatalogData()
    sources = [dict(kind=s.source_type, title=s.title, url=s.url, notes=s.organization, ref=s.id)
               for s in extra.sources]
    if row.get("source_title") or row.get("source_url"):
        item = sea.Source(kind=row.get("source_kind") or "unverified", title=row.get("source_title"),
                          url=row.get("source_url"), published_on=row.get("source_date") or None)
        sources.append({**item.model_dump(mode="json"), "ref": "sheet"})
    if any(len(s["title"]) > 200 for s in sources):
        raise ValueError("来源标题最多 200 字")
    if not sources:
        raise ValueError("需要来源名称和公开链接")
    if row.get("publish_status") not in (None, "", "pending_review", "draft"):
        raise ValueError("导入仅接受候选状态")
    status = row.get("fishing_status") or "unknown"
    if status not in {"unknown", "location_only", "restricted", "prohibited"}:
        raise ValueError("作钓或登船许可须单独审核")
    role = ROLES.get(row["role"], row["role"])
    low, high = row.get("depth_min_m"), row.get("depth_max_m")
    if row.get("depth"):
        if low or high:
            raise ValueError("水深区间与上下限重复")
        match = re.fullmatch(
            r"(\d+(?:\.\d+)?)\s*(?:[～~至–-]\s*(\d+(?:\.\d+)?)\s*米?|(?:米?以上|\+))", row["depth"])
        if not match:
            raise ValueError("水深请填写区间或下限以上")
        low, high = match.groups()
    profile = sea.Profile(role=role, depth_min_m=low or None, depth_max_m=high or None, terrain=row.get("terrain"),
                          methods=[METHODS.get(x, x) for x in split(row.get("methods"))],
                          types=[TYPES.get(x, x) for x in split(row.get("types"))])
    candidate = sea.Candidate(name=row["name"], province=row["province"], city=row["city"],
                              district=row.get("district") or None, profile=profile)
    if not candidate.province or not candidate.city:
        raise ValueError("省份、城市必填")
    key = row.get("catalog_key") or "sea-"+digest([row[k].casefold()
                                                   for k in ("province", "city", "name")]+[row.get("district", "")])[:32]
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,99}", key):
        raise ValueError("资料标识须为 3 至 100 位小写字母、数字、点、横线或下划线")
    accuracy = row.get("accuracy") or extra.coordinate_accuracy
    location = None
    lat, lon = row.get("latitude"), row.get("longitude")
    if lat or lon:
        evidence = row.get("evidence") or extra.coordinate_evidence
        source_ref = extra.coordinate_source_id or "sheet"
        src = next((s for s in sources if s["ref"] == source_ref), None)
        if not (lat and lon and evidence and src and accuracy in {"area_reference", "point"}):
            raise ValueError("坐标需成对提供，并注明来源、精度和依据")
        if accuracy == "point" and (role not in {"fishing_spot", "boarding_site"} or src["kind"] in {"unverified", "community"}):
            raise ValueError("精确点需要点级角色及可核实来源")
        pos = sea.PrivatePosition(source_id=1, latitude=lat, longitude=lon,
                                  coordinate_crs=row.get("coordinate_crs"))
        location = dict(latitude=str(pos.latitude), longitude=str(pos.longitude), accuracy=accuracy,
                        source_ref=source_ref, evidence=evidence)
    elif accuracy != "unverified" or row.get("coordinate_crs") not in (None, "", "UNKNOWN"):
        raise ValueError("无坐标的精度须为 unverified，坐标系须为空或 UNKNOWN")
    area = row.get("sea_area") or None
    if area and len(area) > 40:
        raise ValueError("海域名称或代码最多 40 字")
    species = split(row.get("species"))
    if len(species) > 80 or any(len(n) > 80 for n in species):
        raise ValueError("鱼种名称过长或数量过多")
    if row.get("water_type") not in (None, "", "sea", "other") or len(row.get("description", "")) > 2000:
        raise ValueError("请核对海钓水体类型和介绍长度")
    return dict(base=candidate.model_dump(exclude={"profile"}), key=key, profile=profile.model_dump(mode="json"),
                area=area, water_type=row.get("water_type") or None, sources=sources, location=location,
                species=species, status=status, description=row.get("description") or None,
                original_verification=row.get("verification"), catalog=extra.model_dump(mode="json"))


def row_error(exc):
    if isinstance(exc, ValidationError):
        return "；".join(".".join(map(str, e["loc"]))+" "+e["msg"] for e in exc.errors(include_input=False))[:500]
    return str(exc)[:500]


def safe_csv(value):
    value = str(value or "")
    return "'"+value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value
