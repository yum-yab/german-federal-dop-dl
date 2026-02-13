import json
from pathlib import Path
import sys
from typing import Any, Literal
import requests
import geopandas as gpd
import time
from pyproj import CRS
import math
from shapely import box
from tqdm import tqdm
from pathlib import Path
import logging
import pandas as pd
import argparse

DEFAULT_CHUNK_SIZE: int = 1024 * 1024  # 1Mb default chunk size

POSSIBLE_TARGETS = Literal["th", "mv"]

def load_all_pq_files(p: str| Path, deduplicate: bool = True, date_col: str | None = None):

    input_path = Path(p)
    parquet_files = list(input_path.glob("*.parquet"))

    # Load all parquet files
    gdfs = [gpd.read_parquet(p) for p in parquet_files]
    combined = gpd.GeoDataFrame(
        pd.concat(gdfs, ignore_index=True),
        crs=gdfs[0].crs
    )

    if deduplicate:

        combined["geometry"] = combined.geometry.normalize()

        # Deduplicate full rows
        combined = combined.drop_duplicates()
    
    if date_col:

        combined[date_col] = pd.to_datetime(combined[date_col])
    
    return combined


def get_bbox_grid(gdf: gpd.GeoDataFrame, max_extend: int | float, target_crs: CRS) -> gpd.GeoDataFrame:
    """
    Fill the bounding extent of `gdf` with square boxes of size `max_extend`
    and return only those that intersect the geometry.

    Returns:
        GeoDataFrame containing bbox polygons.
    """

    if gdf.empty:
        return gpd.GeoDataFrame(geometry=[], crs=gdf.crs)

    if gdf.crs != target_crs:
        gdf = gdf.to_crs(target_crs)
    # Merge geometries for faster intersection checks
    geom = gdf.union_all()

    minx, miny, maxx, maxy = geom.bounds

    print(f'Target bounds: {minx}, {miny}, {maxx}, {maxy}')

    # Snap bounds to grid
    grid_min_x = math.floor(minx / max_extend) * max_extend
    grid_min_y = math.floor(miny / max_extend) * max_extend
    grid_max_x = math.ceil(maxx / max_extend) * max_extend
    grid_max_y = math.ceil(maxy / max_extend) * max_extend

    boxes = []

    x = grid_min_x
    while x < grid_max_x:
        y = grid_min_y
        while y < grid_max_y:
            candidate = box(x, y, x + max_extend, y + max_extend)

            if candidate.intersects(geom):
                boxes.append(candidate)

            y += max_extend
        x += max_extend

    return gpd.GeoDataFrame(geometry=boxes, crs=target_crs)

def get_bbox_grid_of_target(target: POSSIBLE_TARGETS) -> gpd.GeoDataFrame:

    germany_states_gdf = gpd.read_file("germany_shapes.json")

    match target:

        case "mv":
            max_extend = 40_000
            target_crs = CRS.from_epsg(25833)

            target_id = "DEMV"
        
        case "th":
            max_extend = 2_500
            target_crs = CRS.from_epsg(25832)

            target_id = "DETH"

        case _:
            raise NotImplementedError()

        
        
    return get_bbox_grid(gdf=germany_states_gdf[germany_states_gdf['id'] == target_id], max_extend=max_extend, target_crs=target_crs)



def get_file_lists_of_bbox(
    target: POSSIBLE_TARGETS, min_x: int, min_y: int, max_x: int, max_y: int
):
    
    bbox = [min_x, min_y, max_x, max_y]

    match target.lower():
        case "th":
            url = "https://geoportal.geoportal-th.de/gaialight-th/_apps/dladownload/_ajax/overview.php"

            query_params = {
                "bbox[]": bbox,
                "crs": "EPSG:25832",
                "minDate": "1943-01-01T00:00:00.000Z",
                "maxDate": "2026-03-01T00:00:00.000Z",
                "minUpdate": "1900-01-01T00:00:00.000Z",
                "maxUpdate": "2026-03-01T00:00:00.000Z",
                "type[]": ["op"],
            }
        case "mv":
            url = (
                "https://laiv.geodaten-mv.de/afgvk/_apps/dladownload/_ajax/overview.php"
            )

            query_params = {
                "bbox[]": bbox,
                "crs": "EPSG:25833",
                "minDate": "2021-03-01T00:00:00.000Z",
                "maxDate": "2025-09-01T00:00:00.000Z",
                "type[]": ["dop20"],
            }
        case _:
            raise NotImplementedError(f"No impl for case {target}")

    # https://geoportal.geoportal-th.de/gaialight-th/_apps/dladownload/_ajax/overview.php?bbox%5B%5D=627868.5508360564&bbox%5B%5D=5616170.26452453&bbox%5B%5D=630990.9931175035&bbox%5B%5D=5618512.096235615&crs=EPSG%3A25832&minDate=1943-01-01T00%3A00%3A00.000Z&maxDate=2026-03-01T00%3A00%3A00.000Z&minUpdate=1900-01-01T00%3A00%3A00.000Z&maxUpdate=2026-03-01T00%3A00%3A00.000Z&type%5B%5D=op


    with requests.get(url, params=query_params) as response:

        response.raise_for_status()

        json_resp = response.json()

        try:
            crs = json_resp["result"]["crs"]["name"]

            gdf = gpd.GeoDataFrame.from_features(json_resp["result"])

            # print(f"Found crs: {gdf.crs}")

            gdf = gdf.set_crs(crs)
            return gdf
        except Exception as e:
            answer = f"Error with result {json.dumps(json_resp)}: {e}"
            # print(answer)
            raise RuntimeError(answer)


def get_img_info():
    url = "https://geoportal.geoportal-th.de/gaialight-th/_apps/dladownload/_ajax/details.php?title=202501 32631_5713&bildflugnr=202501&bildnr=32631_5713&datum=2025-05-01 00:00:00&dateidatum=2025-09-25 12:53:15&gid=598209&type=op&id=598209&_uid=op598209"


def get_multi_selection(ids: list[str], data_type: str = "op"):
    timestamp = int(time.time() * 1000)
    query_params = {
        "type": data_type,
        "id[]": ids,
        "_": timestamp,
        "action": "start",
        # "log[]":
    }

    base_url = (
        "https://geoportal.geoportal-th.de/gaialight-th/_apps/dladownload/multi.php"
    )

    resp = requests.get(base_url, params=query_params)

    return resp.json()




def prepare_single_dl_url(row, target: POSSIBLE_TARGETS) -> str | None:

    match target.lower():
        case "th":

            id = row.gid
            query_params = {
                "type": "op",
                "id": id,
            }

            base_url = (
                "https://geoportal.geoportal-th.de/gaialight-th/_apps/dladownload/download.php"
            )
        case "mv":
            # The base address of the service

            id = row.kachel_nr

            fname = f'dop20rgbi_{id}_2_mv.tif'
            base_url = "https://www.geodaten-mv.de/dienste/dop20_download"

            # The specific query parameters as a dictionary
            query_params = {
                "index": "0",
                "dataset": "f94d17fa-b29b-41f7-a4b8-6e10f1aae38e",
                "file": fname
            }
        case _:
            raise NotImplementedError(f"No impl for case {target}")

    req = requests.Request('GET', base_url, params=query_params)

    return req.prepare().url
        

def generate_filename_from_row(row, target: POSSIBLE_TARGETS) -> str:

    match target.lower():
        case "th":
            bounds_str = "-".join(map(lambda x: str(int(x)), row.geometry.bounds))
            date_str = row.datum.strftime('%Y-%m-%d')
            id = row.gid

            fileext = ".zip"

        case "mv":
            # The base address of the service

            id = row.kachel_nr

            bounds_str = "-".join(map(lambda x: str(int(x)), row.geometry.bounds))
            date_str = row.aktualitaet.strftime('%Y-%m-%d')

            fileext = ".tif"
        case _:
            raise NotImplementedError(f"No impl for case {target}")
    

    return f'{id}_{bounds_str}_{date_str}{fileext}'


def gdf_to_aria2_entries(gdf: gpd.GeoDataFrame, target: POSSIBLE_TARGETS):

    for row in gdf.itertuples():

        dl_url = prepare_single_dl_url(row, target)

        if dl_url is None:
            print(f"ERROR creating dl url for row {row}", file=sys.stderr)
            continue

        yield "\n".join(
            [dl_url, f'\tout={generate_filename_from_row(row, target)}']
        )


        
def single_dl(
    id: str,
    dl_dir: Path,
    isProgressShown: bool = True,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
):
    query_params = {
        "type": "op",
        "id": id,
    }

    base_url = (
        "https://geoportal.geoportal-th.de/gaialight-th/_apps/dladownload/download.php"
    )

    # response = requests.get(base_url, params=query_params, stream=True)

    # if response.status_code != 200:
    #     raise RuntimeError(
    #         f"Could not download file of gid {id}! Code: {response.status_code}, Reason: {response.text}"
    #     )
    # total = int(response.headers.get("Content-Length", 0))
    # downloaded = 0

    dl_prefix = f"Downloading gid {id}"
    if not isProgressShown:
        print(f"{dl_prefix}")

    with requests.get(base_url, params=query_params, stream=True) as response:
        if response.status_code != 200:
            raise RuntimeError(
                f"Could not download file of gid {id}! Code: {response.status_code}, Reason: {response.text}"
            )
        total = int(response.headers.get("Content-Length", 0))
        downloaded = 0

        with open(dl_dir / f"{id}.zip", "wb") as f:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if isProgressShown:
                        print(
                            f"\r{dl_prefix}: {round(downloaded / total * 100, 2)} %",
                            end="",
                        )
            if isProgressShown:
                print()

def download_and_append_files(
    target: POSSIBLE_TARGETS,
    output_gpkg: str | Path,
    filename_template: str = "bbox_{minx}_{miny}_{maxx}_{maxy}.parquet"
):
    """
    Iterates over the bounding boxes in grid_gdf, calls get_file_lists_of_bbox,
    appends results to a GeoPackage, and logs any exceptions.
    
    Parameters:
        grid_gdf: GeoDataFrame with bounding boxes in .geometry
        target: passed to get_file_lists_of_bbox
        output_gpkg: path to output GeoPackage
        layer_name: layer name in GeoPackage
    """

    output_path = Path(output_gpkg)

    # Ensure GeoPackage exists for first write
    if not output_path.exists():
        output_path.mkdir(parents=True)

    grid_gdf = get_bbox_grid_of_target(target)

    for bbox in tqdm(grid_gdf.geometry, desc="Processing bboxes"):
        
            # Extract bbox coordinates
        minx, miny, maxx, maxy = bbox.bounds

            # Call the provided function
        safe_name = filename_template.format(
            minx=int(minx), miny=int(miny), maxx=int(maxx), maxy=int(maxy)
        )
        file_path = output_path / safe_name

        try:
            # Call the provided function
            gdf_files = get_file_lists_of_bbox(target, minx, miny, maxx, maxy)

            if gdf_files is None or gdf_files.empty:
                tqdm.write(f"No files for bbox {bbox.bounds}")
                continue

            # Write to Parquet
            gdf_files.to_parquet(file_path, index=False)
            tqdm.write(f"Wrote {len(gdf_files)} records to {file_path.name}")

        except Exception as e:
            tqdm.write(f"Error for bbox {bbox.bounds}: {e}")



def parse_args() -> tuple[str, Path, bool]:
    parser = argparse.ArgumentParser(description="Download GeoPortal data for a given target.")
    
    _ = parser.add_argument(
        "--target",
        type=str,
        required=True,
        help="Target dataset to download (e.g., 'mv', 'th')"
    )

    _ = parser.add_argument(
        "--path",
        type=Path,
        required=True,
        help="Local directory path"
    )

    # Adding the boolean flag
    _ = parser.add_argument(
        "--asaria",
        action="store_true",
        help="Enable ASARIA mode (default: False)"
    )

    args = parser.parse_args()

    target = str(args.target)
    path = Path(args.path)
    asaria = bool(args.asaria)

    return (target, path, asaria)


def main():
    # bbox = [627868, 5616170, 630990, 5618512]
    # bbox_mini = [627868, 5616170, 627869, 5616171]

    # gdf = get_file_lists_of_bbox(*bbox_mini)

    # gdf.to_file("testresponse.json", driver="GeoJSON")

    # bbox mv

    target, target_path, asaria = parse_args()

    if asaria:
        p = Path(target_path)


        date_col = "aktualitaet" if target.lower() == "mv" else "datum"

        if not p.exists():
            raise RuntimeError(f"P does not exist!")
        
        if p.is_dir():
            gdf = load_all_pq_files(p, deduplicate=True, date_col=date_col)
        else:
            gdf = gpd.read_file(p)
            gdf[date_col] = pd.to_datetime(gdf[date_col])
        
        for entry in gdf_to_aria2_entries(gdf=gdf, target=target):

            print(entry)

    else:


        download_and_append_files(target, output_gpkg=target_path)


    # gdf = gpd.read_file("testresponse.json")
# 
    # gids = gdf["gid"].to_list()
# 
    # resp_json = get_multi_selection(ids=gids[:5])
# 
    # target_path = Path("/home/streitma/workspace/random/th_kachel_dl/tile_dl")
# 
    # single_dl(id=gids[0], dl_dir=target_path)


if __name__ == "__main__":
    main()
