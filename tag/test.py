import requests
import base64
url = "https://api.imgbb.com/1/upload"
key = "5395e3b30cbd2267519f05cf4dd0cf02"
image_path = r"C:\Users\Leo\Desktop\work\tc\dataset\flaticon\images\data_512\3d-arrows-1\2026545.png"
with open(image_path, "rb") as f:
    image = f.read()

image_base64 = base64.b64encode(image).decode("utf-8")

data = requests.post(
    url,
    data={
        "key": key,
        "image": image_base64,
    },
)

print(data.json())