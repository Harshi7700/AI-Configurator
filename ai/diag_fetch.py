
import json
import os
import sys

# Add current dir to path to import local modules
sys.path.append(os.getcwd())

from json_generator import fetch_model_data_from_db

def test_fetch(model_name):
    print(f"Testing fetch for {model_name}...")
    data = fetch_model_data_from_db(model_name)
    if not data:
        print("FAILED to fetch data.")
        return
    
    print(f"Model: {data['model']['description']}")
    features = data.get('features', [])
    print(f"Found {len(features)} features.")
    
    for f in features:
        sys_name = f['system_name']
        opts = f.get('options', [])
        print(f"Feature: {f['feature_name']} (sys: {sys_name}) - {len(opts)} options")
        if len(opts) > 0:
            print(f"  Sample: {opts[0]['code']} - {opts[0]['label']}")

if __name__ == "__main__":
    test_fetch("KEY-GR")
