"""
VisionAgent — Multi-Modal Image Analysis (NEW)
=================================================
API-free, on-device image analysis using OpenCV + Tesseract OCR.

When the Scraper downloads a page:
  1. Extract <img> tags from HTML
  2. Download images that look like charts/graphs (size > 200x200px)
  3. Use OpenCV to detect chart types (bar, line, pie) via contour analysis
  4. Use Pytesseract to OCR text/labels from the image
  5. Compare OCR'd data against the article's text claims

Zero API keys. Zero LLMs. Pure computer vision.
"""

import re
import io
import logging
from typing import List, Dict, Tuple, Optional

logger = logging.getLogger("TruthLensAI.VisionAgent")

# Minimum image dimensions to consider (skip tiny icons/logos)
MIN_WIDTH = 200
MIN_HEIGHT = 200


def _check_dependencies() -> Tuple[bool, str]:
    """Check if OpenCV and Tesseract are available."""
    try:
        import cv2
        import pytesseract
        import numpy as np
        return True, "OK"
    except ImportError as e:
        return False, f"Missing dependency: {e}"


def _download_image(url: str, timeout: int = 10) -> Optional[bytes]:
    """Download an image from URL."""
    try:
        import requests
        resp = requests.get(url, timeout=timeout, headers={
            "User-Agent": "TruthLensAI-Vision/1.0"
        })
        if resp.status_code == 200 and "image" in resp.headers.get("content-type", ""):
            return resp.content
    except Exception as e:
        logger.debug("Failed to download image %s: %s", url, e)
    return None


def _detect_chart_type(image_bytes: bytes) -> Tuple[str, float]:
    """
    Detect if an image is a chart and what type.
    Uses contour analysis and color distribution.
    
    Returns:
        (chart_type, confidence)
        chart_type: "bar", "line", "pie", "table", "unknown", "not_chart"
        confidence: 0.0 to 1.0
    """
    try:
        import cv2
        import numpy as np
        
        # Decode image
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        
        if img is None:
            return "not_chart", 0.0
        
        h, w = img.shape[:2]
        if h < MIN_HEIGHT or w < MIN_WIDTH:
            return "not_chart", 0.0
        
        # Convert to grayscale
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        
        # Edge detection
        edges = cv2.Canny(gray, 50, 150)
        
        # Find contours
        contours, _ = cv2.findContours(edges, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        
        if not contours:
            return "not_chart", 0.0
        
        # Analyze contour properties
        num_contours = len(contours)
        
        # Count rectangular contours (bars)
        rectangles = 0
        circles = 0
        lines_detected = 0
        
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 100:
                continue
            
            # Approximate the contour
            peri = cv2.arcLength(cnt, True)
            if peri == 0:
                continue
            approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
            
            # Rectangle detection (4 vertices)
            if len(approx) == 4:
                rectangles += 1
            
            # Circle detection (many vertices, high circularity)
            if len(approx) > 8:
                circularity = 4 * 3.14159 * area / (peri * peri)
                if circularity > 0.7:
                    circles += 1
        
        # Line detection using HoughLines
        lines = cv2.HoughLinesP(edges, 1, 3.14159 / 180, threshold=50,
                                minLineLength=w * 0.1, maxLineGap=10)
        if lines is not None:
            lines_detected = len(lines)
        
        # Decision logic
        total_significant = rectangles + circles + lines_detected
        
        if total_significant < 3:
            return "not_chart", 0.1
        
        # Pie chart: many circles, few rectangles
        if circles > 2 and circles > rectangles:
            confidence = min(1.0, circles / 5)
            return "pie", confidence
        
        # Bar chart: many rectangles aligned
        if rectangles > 3 and rectangles > circles:
            confidence = min(1.0, rectangles / 8)
            return "bar", confidence
        
        # Line chart: many lines, few rectangles
        if lines_detected > 5 and lines_detected > rectangles:
            confidence = min(1.0, lines_detected / 15)
            return "line", confidence
        
        # Table: grid-like structure (many rectangles + lines)
        if rectangles > 5 and lines_detected > 5:
            return "table", 0.6
        
        # Has chart-like features but can't classify
        return "unknown", 0.3
        
    except Exception as e:
        logger.debug("Chart detection error: %s", e)
        return "not_chart", 0.0


def _ocr_image(image_bytes: bytes) -> str:
    """Extract text from an image using Tesseract OCR."""
    try:
        import cv2
        import numpy as np
        import pytesseract
        
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        
        if img is None:
            return ""
        
        # Preprocessing for better OCR
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # Apply threshold to get black and white image
        _, thresh = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        
        # OCR
        text = pytesseract.image_to_string(thresh, config="--psm 6")
        
        # Clean up
        text = re.sub(r'\s+', ' ', text).strip()
        return text
        
    except Exception as e:
        logger.debug("OCR error: %s", e)
        return ""


def _extract_numbers(text: str) -> List[float]:
    """Extract numerical values from text."""
    numbers = re.findall(r'[\d,]+\.?\d*', text)
    result = []
    for n in numbers:
        try:
            result.append(float(n.replace(",", "")))
        except ValueError:
            continue
    return result


def _compare_ocr_to_article(ocr_text: str, article_text: str) -> Dict:
    """
    Compare OCR'd text from an image against the article's text.
    Check if numbers/labels in the image match the article's claims.
    """
    if not ocr_text or not article_text:
        return {"matches": False, "confidence": 0.0, "reason": "Insufficient text"}
    
    # Extract numbers from both
    ocr_numbers = _extract_numbers(ocr_text)
    article_numbers = _extract_numbers(article_text[:5000])
    
    if not ocr_numbers:
        return {"matches": False, "confidence": 0.0, "reason": "No numbers found in image"}
    
    # Check overlap
    matching_numbers = 0
    for ocr_num in ocr_numbers:
        for article_num in article_numbers:
            # Allow 5% tolerance for rounding
            if abs(ocr_num - article_num) <= max(abs(ocr_num) * 0.05, 0.5):
                matching_numbers += 1
                break
    
    match_ratio = matching_numbers / max(len(ocr_numbers), 1)
    
    # Also check text label overlap
    ocr_words = set(re.findall(r'\b[a-zA-Z]{3,}\b', ocr_text.lower()))
    article_words = set(re.findall(r'\b[a-zA-Z]{3,}\b', article_text[:5000].lower()))
    
    common_words = {"the", "and", "for", "that", "this", "with", "from", "are", "was", "were"}
    ocr_words -= common_words
    
    if ocr_words:
        word_overlap = len(ocr_words & article_words) / max(len(ocr_words), 1)
    else:
        word_overlap = 0.0
    
    combined_confidence = (match_ratio * 0.6 + word_overlap * 0.4)
    
    return {
        "matches": combined_confidence > 0.3,
        "confidence": round(combined_confidence, 2),
        "ocr_numbers_found": len(ocr_numbers),
        "matching_numbers": matching_numbers,
        "word_overlap": round(word_overlap, 2),
        "reason": f"{'Image data matches' if combined_confidence > 0.3 else 'Image data does NOT match'} article text "
                  f"({matching_numbers}/{len(ocr_numbers)} numbers match, {word_overlap:.0%} word overlap)"
    }


def extract_image_urls(html: str, base_url: str = "") -> List[str]:
    """Extract image URLs from HTML content."""
    # Find all img src attributes
    img_pattern = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)
    urls = img_pattern.findall(html)
    
    # Filter and normalize
    result = []
    for url in urls:
        # Skip data URIs and tiny icons
        if url.startswith("data:") or "icon" in url.lower() or "logo" in url.lower():
            continue
        if "avatar" in url.lower() or "thumbnail" in url.lower():
            continue
        
        # Make absolute URL
        if url.startswith("//"):
            url = "https:" + url
        elif url.startswith("/") and base_url:
            url = base_url.rstrip("/") + url
        elif not url.startswith("http"):
            continue
        
        # Filter by file extension
        if any(ext in url.lower() for ext in [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"]):
            result.append(url)
    
    return result[:10]  # Max 10 images per page


async def run_vision_agent(documents):
    """
    Analyze charts/graphs/images found in scraped documents.

    Primary path: NVIDIA NIM vision model (meta/llama-3.2-90b-vision-instruct).
    Fallback: local OpenCV chart detection + Tesseract OCR.
    Returns a list of chart-analysis dicts (may be empty).

    NOTE: previously this body was accidentally indented inside
    extract_image_urls() after its return, so it never ran. Fixed (plan §1.4#1).
    """
    from utils.agents.llm_utils import get_nvidia_client
    client = get_nvidia_client()
    
    # If no LLM client, enforce dependencies check for local OpenCV/Tesseract fallback
    if not client:
        available, msg = _check_dependencies()
        if not available:
            logger.info("🖼️ VisionAgent: Skipping — %s", msg)
            return []
            
    logger.info("🖼️ VisionAgent: Analyzing images in %d documents", len(documents))
    results = []
    
    for doc in documents:
        content = doc.get("content", "")
        url = doc.get("url", "")
        
        image_urls = extract_image_urls(content, url)
        if not image_urls:
            continue
            
        for img_url in image_urls[:3]:  # Max 3 images per document
            # Download image
            img_bytes = _download_image(img_url)
            if not img_bytes:
                continue
                
            analyzed = False
            if client:
                try:
                    import base64
                    base64_image = base64.b64encode(img_bytes).decode('utf-8')
                    
                    system_prompt = (
                        "You are an expert fact-checking chart analyst. You will be given an image of a chart or table, "
                        "along with the text of the article it was found in.\n"
                        "Your task is to analyze the image and output ONLY a valid JSON object with the following keys:\n"
                        "  - 'is_chart': true if the image is a chart, graph, or table; false otherwise\n"
                        "  - 'chart_type': 'bar', 'line', 'pie', 'table', or 'unknown' (or 'not_chart' if is_chart is false)\n"
                        "  - 'chart_confidence': float (0.0 to 1.0) representing your confidence that this is a chart\n"
                        "  - 'ocr_text': a summary of the text, labels, and numbers you read from the chart\n"
                        "  - 'comparison': a dictionary containing:\n"
                        "      - 'matches': boolean (does the data in the chart match/corroborate the article claims?)\n"
                        "      - 'confidence': float (0.0 to 1.0)\n"
                        "      - 'reason': a short, one-sentence explanation of why it matches or contradicts the article text.\n"
                        "Return ONLY the JSON object. Do not wrap it in markdown code blocks."
                    )
                    
                    user_prompt = f"Article Text:\n\"\"\"\n{content[:4000]}\n\"\"\""
                    
                    import asyncio
                    completion = await asyncio.to_thread(
                        client.chat.completions.create,
                        model="meta/llama-3.2-90b-vision-instruct",
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": user_prompt},
                                    {
                                        "type": "image_url",
                                        "image_url": {
                                            "url": f"data:image/jpeg;base64,{base64_image}"
                                        }
                                    }
                                ]
                            }
                        ],
                        temperature=0.1,
                        max_tokens=600
                    )
                    response_text = completion.choices[0].message.content.strip()
                    if response_text.startswith("```"):
                        response_text = response_text.split("\n", 1)[1] if "\n" in response_text else response_text[3:]
                    if response_text.endswith("```"):
                        response_text = response_text[:-3]
                    response_text = response_text.strip()
                    
                    import json
                    parsed = json.loads(response_text)
                    
                    if parsed.get("is_chart"):
                        result = {
                            "source_url": url,
                            "image_url": img_url,
                            "domain": doc.get("domain", ""),
                            "chart_type": parsed.get("chart_type", "unknown"),
                            "chart_confidence": round(parsed.get("chart_confidence", 0.5), 2),
                            "ocr_text": parsed.get("ocr_text", "")[:500],
                            "comparison": parsed.get("comparison", {}),
                        }
                        results.append(result)
                        logger.info(
                            "🖼️ VisionAgent (NIM): Found %s chart in %s (confidence: %.2f, matches: %s)",
                            result["chart_type"], doc.get("domain", ""), result["chart_confidence"], result["comparison"].get("matches", False)
                        )
                    analyzed = True
                except Exception as e:
                    logger.error("🖼️ VisionAgent: Nvidia NIM vision failed, falling back to local. Error: %s", e)
                    analyzed = False
            
            if not analyzed:
                # Local OpenCV/Tesseract fallback
                dep_available, _ = _check_dependencies()
                if not dep_available:
                    continue
                    
                chart_type, chart_confidence = _detect_chart_type(img_bytes)
                if chart_type == "not_chart" or chart_confidence < 0.2:
                    continue
                    
                ocr_text = _ocr_image(img_bytes)
                if not ocr_text:
                    continue
                    
                comparison = _compare_ocr_to_article(ocr_text, content)
                result = {
                    "source_url": url,
                    "image_url": img_url,
                    "domain": doc.get("domain", ""),
                    "chart_type": chart_type,
                    "chart_confidence": round(chart_confidence, 2),
                    "ocr_text": ocr_text[:500],
                    "comparison": comparison,
                }
                results.append(result)
                logger.info(
                    "🖼️ VisionAgent (Local): Found %s chart in %s (confidence: %.2f, matches: %s)",
                    chart_type, doc.get("domain", ""), chart_confidence, comparison.get("matches", False)
                )
    
    logger.info("🖼️ VisionAgent: Analyzed %d charts across all documents", len(results))
    return results
