import os
import time
import json
import requests
import psycopg2

def wait_for_service(url, name, timeout=300):

    print(f"Waiting for {name} service...")

    start = time.time()

    while True:

        try:

            response = requests.get(url)

            if response.status_code == 200:

                print(f"{name} service is ready.")
                return

        except Exception:
            pass

        if time.time() - start > timeout:

            raise Exception(f"{name} service timeout")

        time.sleep(5)

#READ_URL = os.getenv("READ_URL")
#LAYOUT_URL = os.getenv("LAYOUT_URL")
OCR_URL = os.getenv("OCR_URL")

AZURE_ENDPOINT = os.getenv("AZURE_ENDPOINT")
AZURE_KEY = os.getenv("AZURE_KEY")
MODEL_ID = os.getenv("MODEL_ID")

DB_HOST = os.getenv("DB_HOST")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")

DATA_FOLDER = "/data_jpeg"

MAX_RETRIES = 30
RETRY_DELAY = 2

conn = None

for attempt in range(MAX_RETRIES):

    try:

        print(f"Connecting to PostgreSQL... attempt {attempt + 1}")

        conn = psycopg2.connect(
        host=DB_HOST,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASS
        )

        print("PostgreSQL connected.")

        break

    except psycopg2.OperationalError as e:

        print("PostgreSQL not ready yet...")
        print(e)

        time.sleep(RETRY_DELAY)

if conn is None:
    raise Exception("Failed to connect to PostgreSQL.")

cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS ocr_results (
    id SERIAL PRIMARY KEY,
    filename TEXT,
    document_result JSONB,
    extraction_result JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")

conn.commit()

cloud_headers = {
    "Ocp-Apim-Subscription-Key": AZURE_KEY,
    "Content-Type": "application/octet-stream"
}

for filename in os.listdir(DATA_FOLDER):

    filepath = os.path.join(DATA_FOLDER, filename)

    if not filename.lower().endswith((".jpg", ".jpeg", ".png")):
        continue

    print(f"\nProcessing: {filename}")

wait_for_service(
    "http://azure-cognitive-service-document:5050/ready",
    "DOCUMENT"
)

    #
    # STEP 1 — LOCAL READ OCR
    #

#    print("Running local READ OCR...")
#
#    read_url = (
#        f"{READ_URL}/formrecognizer/documentModels/"
#        f"prebuilt-read:analyze?api-version=2023-07-31"
#    )
#
#    with open(filepath, "rb") as f:
#
#        read_response = requests.post(
#            read_url,
#            headers={"Content-Type": "application/octet-stream"},
#            data=f
#        )
#
#    if read_response.status_code != 202:
#        print("READ failed")
#        print(read_response.text)
#        continue
#
#    read_operation = read_response.headers["operation-location"]
#
#    while True:
#
#        poll = requests.get(read_operation)
#
#        read_result = poll.json()
#
#        status = read_result.get("status")
#
#        print(f"READ status: {status}")
#
#        if status == "succeeded":
#            break
#
#        if status == "failed":
#            break
#
#        time.sleep(2)

    #
    # STEP 2 — LOCAL LAYOUT
    #

#    print("Running local LAYOUT analysis...")
#
#    layout_url = (
#        f"{LAYOUT_URL}/formrecognizer/documentModels/"
#        f"prebuilt-layout:analyze?api-version=2023-07-31"
#    )
#
#    with open(filepath, "rb") as f:
#
#        layout_response = requests.post(
#            layout_url,
#            headers={"Content-Type": "application/octet-stream"},
#            data=f
#        )
#
#    if layout_response.status_code != 202:
#        print("LAYOUT failed")
#        print(layout_response.text)
#        continue
#
#    layout_operation = layout_response.headers["operation-location"]
#
#    while True:
#
#        poll = requests.get(layout_operation)
#
#        layout_result = poll.json()
#
#        status = layout_result.get("status")
#
#        print(f"LAYOUT status: {status}")
#
#        if status == "succeeded":
#            break
#
#        if status == "failed":
#            break
#
#        time.sleep(2)

    # Local Read OCR
print("Running local document analysis...")

document_url = (
    f"{DOCUMENT_URL}/formrecognizer/documentModels/"
    f"prebuilt-layout:analyze?api-version=2023-07-31"
)

with open(filepath, "rb") as f:

    response = requests.post(
        document_url,
        headers={
            "Content-Type": "application/octet-stream"
        },
        data=f
    )

if response.status_code != 202:

    print("DOCUMENT ANALYSIS FAILED")
    print(response.text)

    raise Exception("Document analysis failed")

operation_url = response.headers["operation-location"]

while True:

    poll = requests.get(operation_url)

    result = poll.json()

    status = result.get("status")

    print(f"DOCUMENT status: {status}")

    if status == "succeeded":
        break

    if status == "failed":
        break

    time.sleep(2)

    #
    # STEP 3 — CLOUD NEURAL EXTRACTION
    #

    print("Running cloud neural extraction...")

    cloud_url = (
        f"{AZURE_ENDPOINT}"
        f"formrecognizer/documentModels/"
        f"{MODEL_ID}:analyze"
        f"?api-version=2023-07-31"
    )

    with open(filepath, "rb") as f:

        extraction_response = requests.post(
            cloud_url,
            headers=cloud_headers,
            data=f
        )

    if extraction_response.status_code != 202:
        print("EXTRACTION failed")
        print(extraction_response.text)
        continue

    extraction_operation = extraction_response.headers["operation-location"]

    while True:

        poll = requests.get(
            extraction_operation,
            headers={
                "Ocp-Apim-Subscription-Key": AZURE_KEY
            }
        )

        extraction_result = poll.json()

        status = extraction_result.get("status")

        print(f"EXTRACTION status: {status}")

        if status == "succeeded":
            break

        if status == "failed":
            break

        time.sleep(3)

    #
    # SAVE DATABASE
    #

    cursor.execute("""
    INSERT INTO ocr_results (
        filename,
        result,
        extraction_result
    )
    VALUES (%s, %s, %s)
    """, (
        filename,
        json.dumps(document_result),
        json.dumps(extraction_result)
    ))

    conn.commit()

    print(f"Saved: {filename}")

cursor.close()
conn.close()

print("\nAll processing completed.")
