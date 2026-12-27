#!/bin/sh
# Build or refresh the index, then open the dashboard in the browser.
# Set LIBRARY_SCIENCE when the library-science clone is not beside this folder.
set -e
cd "$(dirname "$0")"
python3 build-index.py
quarto serve dashboard.qmd --browser
