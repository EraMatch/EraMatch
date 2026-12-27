FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ocr model for scanned cvs, cached in the image (own licence, see README)
RUN python -c "from liteparse import models; models.pull('ocria-nano')"

# Copy application
COPY . .

# Expose port
EXPOSE 8001

# Run the application
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
