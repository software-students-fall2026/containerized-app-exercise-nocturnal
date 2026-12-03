# match python versions
FROM python:3.13-slim-trixie AS packages
WORKDIR /build
#install dependencies into the image
COPY requirements.txt .
RUN pip install --no-cache-dir --target /packages -r requirements.txt

FROM gcr.io/distroless/python3-debian13:nonroot
#set the working directory in the image
WORKDIR /app
COPY --from=packages /packages /app/
# add files from local machine into a Docker image
COPY app.py auth.py ./
COPY templates templates
COPY static static
# expose port that the Flask app is running on
EXPOSE 5000
CMD ["-m", "flask", "run", "--host=0.0.0.0"]
