# Automated German DOP download


This project aims to make it possible to download DOP tiles from german federal state websites to make it accessible for large scale analysis.


## Scope

Currently supported are the websites of Thüringen an Mecklenburg-Vorpommern

## Usage

**Step 1:**

First this repo needs to be set up (after cloning it with git), recommended is the *uv* tool:

```bash
uv sync 
```

or just use pip (recommended are venvs):

```bash
pip install -r requirements.txt
```

**Step 2**

First part is to access the IDs if the tiles, which can then be downloaded using tools build for that purpose, like [aria2](https://aria2.github.io/).
Reason for this is easy reproducability.

For this just run (supported targets are `mv` for Mecklenburg-Vorpommern and `th` for Thüringen):

```bash
uv run python main.py --target ${TARGET_ID} --path ${TARGET_PATH}
```

This the querys the federal state by bounding boxes, accoring to the supportet limits (can be adapted in the script if it fails):

![alt text](assets/th_grid.png)


Results are saved in the target dir path as parquet.

**Step 3:**

For downloading I implemented an export function that makes it able to be processed by aria2 dowloader. Simply run 

```bash
uv run python main.py --target ${TARGET_ID} --path ${TARGET_PATH} --asaria > target_dl_dump.txt
```

and then run aria in your preferred config.