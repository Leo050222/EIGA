from prompt import prompt
from client import get_client, get_collection
import re

base_image_path = r'dataset\flaticon\images\data_512'
gpt_client = get_client("gpt-5")
colletcion = get_collection()

def extract_tags(res: str) -> dict:
    pattern = r"\{(.+?)\}"
    match = re.search(pattern, long_input_string, re.DOTALL)
    if match:
        dict_str = match.group(0).strip()
        return json.loads(dict_str)
    else:
        return {}

def main():
    
