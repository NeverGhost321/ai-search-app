from flask import Flask, request, jsonify
import requests
import xml.etree.ElementTree as ET

app = Flask(__name__)

# arXiv API namespace
ARXIV_NS = {"arxiv": "http://www.w3.org/2005/Atom"}

@app.route('/search', methods=['POST'])
def search():
    data = request.json
    query = data.get('query', '')
    if not query:
        return jsonify({"error": "Query is required"}), 400

    try:
        # Запрос к arXiv API
        url = f"http://export.arxiv.org/api/query?search_query=all:{query}&start=0&max_results=5&sortBy=relevance&cat:cs.AI"
        response = requests.get(url)
        response.raise_for_status()

        # Парсинг XML ответа
        root = ET.fromstring(response.text)
        results = []
        for entry in root.findall("arxiv:entry", ARXIV_NS):
            title = entry.find("arxiv:title", ARXIV_NS).text.strip()
            summary = entry.find("arxiv:summary", ARXIV_NS).text.strip()
            link = entry.find("arxiv:link[@title='pdf']", ARXIV_NS).get('href')
            results.append({"title": title, "summary": summary, "link": link})

        return jsonify({"results": results})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True)