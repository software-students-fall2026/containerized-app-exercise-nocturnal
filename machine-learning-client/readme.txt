machine learning client

this cheeky client uses a pre-trained yolo-world model to spot ingredients in a fridge photo. it saves the original photo and its predictions to mongodb.

what gets saved

once mongodb saves the scan, /detect returns id and detections. each detection has an ingredient name and confidence score. for example:

{
  "scan_id": "665112233445566778899aab",
  "detections": [{"name": "apple", "confidence": 0.87}]
}

note: an empty list means model found no ingredients. missing or invalid image returns 400, oversized request returns 413, and other photo formats return 415.

each upload creates a document in fridge.scans. aforementioned scan_id is string form of _id. another example: 

{
  _id: ObjectId("665112233445566778899aab"),
  image: BinData(0, "..."),
  image_type: "image/jpeg",
  detections: [{name: "apple", confidence: 0.87}]
}

the image field holds original upload for web app. image_type comes from the decoded photo.

groceries.json groups the search labels by category. this can be expanded if desired but required rebuilding!!