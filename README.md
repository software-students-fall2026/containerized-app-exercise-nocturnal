# Dubious Fridge Chef
[![ML Client Tests](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/ci.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/ci.yml)
[![Web App Tests](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/web-app.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/web-app.yml)
[![LLM Client Tests](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/llm-client.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/llm-client.yml)
[![lint-free](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/lint.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal/actions/workflows/lint.yml)

Create an account and upload a fridge photo. Review what Team Nocturnal’s chef thinks he saw, and he’ll write you a recipe using those ingredients. Be warned—the chef is carrying a grudge for some reason. You may be inclined to send this recipe to your worst enemy instead. Your account will save the photo and recipe in case you lose either one. 

## Task Board

[Project task board](https://github.com/orgs/software-students-fall2026/projects/111)

## Team

- [Christina Lin](https://github.com/christinalin06)
- [Daniel Zhang](https://github.com/danielzhang04)
- [Jason Wang](https://github.com/TirpitzS128)
- [Rishi Ajoykumar](https://github.com/ajoykumarrishi)
- [Matthew Chen](https://github.com/23matthewc)

## Run Locally

You’ll need Docker running with Compose installed. Docker Desktop will do. Our chef requires no configuration. Compose will start MongoDB for you, and you won’t need an `.env` file, API keys, or starter data.

1. Clone the repository.
   ```bash
   git clone https://github.com/software-students-fall2026/containerized-app-exercise-nocturnal.git
   ```

2. Open the project folder and start the app.

   ```bash
   cd containerized-app-exercise-nocturnal
   docker compose up --build
   ```

3. Open [localhost:8000](http://localhost:8000).

## Suggested Test

1. Create an account and upload a fridge photo. We have fridge photos available in our test directory. Feel free to use [this photo](machine-learning-client/tests/images/015011cc-fruit_109.jpg).
2. Review the ingredients and adjust any names or quantities the chef got wrong (he doesn't have the best eyes).
3. Select **Generate dubious recipe**. You can find the recipe again in **Recipe history** or select **Try again** for another take on the same ingredients. 

## Safely stop

1. Press `Ctrl+C` in the terminal where the app is running. 
2. From within the project folder, run:

   ```bash
   docker compose down
   ```

Your accounts, photos, and recipes will stay saved. 

## Some drawbacks

- The first time you run the app, it downloads two machine learning models. Sometimes, the web page opens before the chef is ready to cook. This process can take 5–10 minutes, depending on your device and internet connection. 
- Use a JPEG or PNG image under 10 MB. Convert other images to one of these formats before uploading them, or the chef will reject you. 
- The chef can count visible items. However, he does not know how much milk is left in your carton, for instance, and may suggest a recipe that you cannot make. 
- Each recipe considers up to eight ingredients. “Leftovers” lists the ingredients the chef skipped.
- In one Team Nocturnal test, banana and yogurt became *Banana-Lime Yogurt Parfait*. The lime took credit and contributed nothing.