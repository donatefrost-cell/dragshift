from PyInstaller.utils.hooks import collect_data_files

# DragShift uses the core PDF API. The optional layout models are not required.
datas = collect_data_files("pymupdf", excludes=["layout/**"])
excludedimports = ["pymupdf.layout", "pymupdf4llm"]
