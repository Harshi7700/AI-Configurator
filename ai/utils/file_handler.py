"""Utilities for handling uploaded ZIP archives."""

import os
import zipfile
from typing import List

def handle_zip_upload(uploaded_file, extract_path: str) -> List[str]:
    """
    Persist, extract, and return file paths from an uploaded ZIP archive.
    """
    os.makedirs(extract_path, exist_ok=True)
    zip_path = os.path.join(extract_path, uploaded_file.name)
    
    # Save the uploaded file
    with open(zip_path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    
    # Extract files
    extracted_files = []
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        zip_ref.extractall(extract_path)
        extracted_files = zip_ref.namelist()
    
    # Clean up the zip file
    os.remove(zip_path)
    
    # Return the list of extracted file paths
    return [os.path.join(extract_path, f) for f in extracted_files]
