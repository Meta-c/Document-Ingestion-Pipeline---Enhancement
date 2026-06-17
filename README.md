# Document Ingestion Pipeline

A robust, enterprise-grade document processing pipeline that transforms various document formats into searchable, semantically-chunked content within **IBM Watson Discovery**. Built for production environments with comprehensive error handling, quality control, and multi-language support.

---

## 🎯 Overview

This pipeline orchestrates three main stages to process documents end-to-end:

1. **📄 Document Parsing** - OCR, table extraction, and image description
2. **✂️ Semantic Chunking** - Intelligent content segmentation with optimization
3. **☁️ Watson Discovery Upload** - Reliable indexing with retry mechanisms

### Key Features

- ✅ **Multi-format Support**: PDF, DOCX, XLSX, PPTX, HTML, Markdown
- ✅ **Intelligent OCR**: Automatic language detection (Arabic/English) with multiple OCR engines
- ✅ **Advanced Table Recognition**: TableFormer model for accurate structure extraction
- ✅ **AI-Powered Image Descriptions**: Optional Watsonx AI vision model integration
- ✅ **Quality Control**: Automatic rejection of low-quality documents
- ✅ **Robust Error Handling**: Graceful degradation with comprehensive logging
- ✅ **Semantic Chunking**: Three strategies with automatic optimization
- ✅ **Production-Ready**: Retry logic, atomic operations, and statistics tracking

---

## 🏗️ Architecture

```mermaid
flowchart LR
    A[📁 Input Documents] --> B[🔍 Stage 1: Parsing]
    B --> C[✂️ Stage 2: Chunking]
    C --> D[☁️ Stage 3: Upload]
    D --> E[🔎 Watson Discovery]
    
    style A fill:#1a237e,stroke:#283593,color:#fff
    style B fill:#004d40,stroke:#00695c,color:#fff
    style C fill:#4a148c,stroke:#6a1b9a,color:#fff
    style D fill:#b71c1c,stroke:#c62828,color:#fff
    style E fill:#1b5e20,stroke:#2e7d32,color:#fff
```

### Pipeline Flow

**Stage 1: Document Parsing** ([`data_parsing_v2.py`](src/data_parsing_v2.py))
- OCR analysis and language detection
- Table structure recognition (TableFormer)
- Optional image description (Watsonx AI VLM)
- Document cleaning and quality validation
- Markdown export

**Stage 2: Semantic Chunking** ([`data_chunking.py`](src/data_chunking.py))
- HybridChunker (semantic + structural)
- Markdown header-based splitting
- Recursive character splitting
- Automatic chunk optimization (min 256 tokens)
- Metadata enrichment

**Stage 3: Watson Discovery Upload** ([`wd_uploading.py`](src/wd_uploading.py))
- Project and collection management
- JSON document formatting
- Exponential backoff retry (3 attempts)
- Upload statistics tracking

---

## 🚀 Quick Start

### Prerequisites

- Python 3.8+
- IBM Watson Discovery instance
- IBM Watsonx AI credentials (optional, for image descriptions)

### Installation

```bash
# Clone the repository
git clone <repository-url>
cd document-ingestion-pipeline

# Install dependencies
pip install -r requirements.txt
```

### Configuration

1. **Create `.env` file** in `src/` directory:

```bash
# Watson Discovery Credentials
WD_BEARER_TOKEN=your_bearer_token
WD_URL=https://your-watson-discovery-url

# Watsonx AI Credentials (optional)
WX_API_KEY=your_watsonx_api_key
WX_PROJECT_ID=your_project_id
WX_URL=https://your-watsonx-url
```

2. **Configure `config/parameters.json`**:

```json
{
  "wd_project_name": "YourProjectName",
  "wd_collection_name": "YourCollectionName",
  "input_directory": "sample",
  "output_directory": "results",
  "ocr_method": "SuryaOCR",
  "chunker_method": "HybridChunker",
  "image_textualization": false,
  "tokenizer_hybrid_chunk_txt": "path/to/jina-embeddings-v3",
  "tokenizer_max_tokens_txt": 1024,
  "tokenizer_hybrid_chunk_excel": "path/to/jina-embeddings-v3",
  "tokenizer_max_tokens_excel": 1024,
  "md_table_serial": false
}
```

### Run the Pipeline

```bash
cd src
python main.py
```

---

## 📋 Configuration Options

### OCR Methods

| Method | Description | Use Case |
|--------|-------------|----------|
| `SuryaOCR` | Multilingual OCR (Arabic + English) | Dual-language documents |
| `EasyOCR` | General-purpose OCR | Standard documents |
| `TesseractOCR` | Traditional OCR engine | Legacy compatibility |
| `NoOCR` | Text-based extraction only | Native PDF/HTML |

### Chunking Strategies

| Strategy | Description | Best For |
|----------|-------------|----------|
| `HybridChunker` | Semantic + structural (recommended) | Complex documents with tables/lists |
| `MDChunker` | Header-based splitting (H1-H3) | Well-structured markdown |
| `RecursiveChunker` | Character-based with markdown awareness | Simple text documents |

---

## 📊 Error Handling

The pipeline implements **multi-layered error handling** for maximum resilience:

### Error Handling Strategies

| Error Type | Strategy | Impact |
|------------|----------|--------|
| Missing credentials | Fatal error, terminate | ❌ Pipeline stops |
| File not found | Log, skip document | ⚠️ Continue processing |
| Low quality document | Move to rejected folder | 📁 Quarantine for review |
| Network timeout | Retry 3x with exponential backoff | ⚡ Auto-recovery |
| API error | Log, fail upload | ⚠️ Continue to next chunk |
| Per-document failure | Log, continue | ✅ Pipeline resilience |

### Quality Control

Documents are automatically rejected if:
- OCR confidence score is below threshold
- Document structure cannot be parsed
- File is corrupted or malformed

Rejected documents are moved to `output_directory/Rejected Documents/` for manual review.

---

## 📁 Project Structure

```
document-ingestion-pipeline/
├── src/
│   ├── main.py                          # Pipeline orchestration
│   ├── data_parsing_v2.py               # Document parsing & OCR
│   ├── data_chunking.py                 # Semantic chunking
│   ├── wd_uploading.py                  # Watson Discovery upload
│   ├── models.py                        # Data models
│   ├── .env                             # Environment variables
│   └── postprocessing/
│       ├── chunking_optimizing.py       # Chunk optimization
│       └── table_merging.py             # Table post-processing
├── config/
│   └── parameters.json                  # Pipeline configuration
├── logs/                                # Rotating log files
├── sample/                              # Sample input documents
├── results/                             # Processed output
├── requirements.txt                     # Python dependencies
└── README.md                            # This file
```

---

## 🔧 Advanced Usage

### Upload Pre-Chunked Files

If you have already processed documents and want to upload existing chunks:

```python
from wd_uploading import DiscoveryLoader
from models import DocumentChunk

# Initialize loader
loader = DiscoveryLoader(
    discovery_token="your_token",
    discovery_url="your_url"
)

# Load your chunks
chunks = [
    DocumentChunk(
        content="Your text content",
        title="Section 1",
        filename="document.pdf",
        location="/path/to/docs",
        metadata={"normalized_filename": "document", "chunk_index": 0}
    ),
    # ... more chunks
]

# Upload
loader.build_index(
    project_name="MyProject",
    collection_name="MyCollection",
    data=chunks,
    loaded=True
)
```

### Custom Chunking Parameters

Adjust chunking behavior in `config/parameters.json`:

```json
{
  "tokenizer_max_tokens_txt": 1024,    // Max tokens per chunk
  "chunker_method": "HybridChunker",   // Chunking strategy
  "md_table_serial": false             // Markdown table serialization
}
```

---

## 📈 Monitoring & Logging

### Log Files

Logs are stored in `logs/` with rotating file handlers:
- **Format**: `app_YYYY-MM-DD_HH-MM-SS.log`
- **Max Size**: 1MB per file
- **Backup Count**: 5 files
- **Level**: INFO (configurable)

### Log Contents

- Document processing status
- OCR decisions and quality scores
- Chunk generation statistics
- Upload success/failure tracking
- Error details with stack traces

### Example Log Output

```
2026-06-17 14:30:15 - INFO - Starting document processing pipeline
2026-06-17 14:30:16 - INFO - Processing document: sample/document.pdf
2026-06-17 14:30:18 - INFO - OCR enabled for: sample/document.pdf
2026-06-17 14:30:25 - INFO - Document Preprocessing mean score is EXCELLENT
2026-06-17 14:30:30 - INFO - Completed hybrid chunking. Generated 15 chunks.
2026-06-17 14:30:35 - INFO - Upload Complete: 15 succeed, 0 failed out of 15 total
```

---

## 🛠️ Technologies

### Core Frameworks
- **Docling** (v2.0+) - Document understanding framework
- **Docling-Core** - Core document processing
- **Docling-Surya** - Multilingual OCR

### OCR Engines
- **SuryaOCR** - Multilingual OCR (Arabic/English)
- **EasyOCR** - General-purpose OCR
- **TesseractOCR** - Traditional OCR

### AI Models
- **IBM Watsonx AI** - Llama 3.2 90B Vision (image descriptions)
- **HuggingFace Transformers** - Model loading and inference
- **Jina Embeddings v3** - Text tokenization
- **TableFormer** - Table structure recognition
- **MS MARCO Cross-Encoder** - Reranking (in RAG assistant)

### Chunking & Processing
- **LangChain Text Splitters** - Markdown and recursive splitting
- **Custom HybridChunker** - Semantic + structural chunking

### Search & Indexing
- **IBM Watson Discovery v2** - Enterprise search platform

### Supporting Libraries
- **PyTorch** - Deep learning framework
- **Pandas** - Data manipulation
- **PDFPlumber** - PDF text extraction
- **Python-dotenv** - Environment management

---

## 🤝 Contributing

Contributions are welcome! Please follow these guidelines:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📄 License

This project is licensed under the MIT License - see the LICENSE file for details.

---

## 🆘 Support

For issues, questions, or contributions:
- **Issues**: Open an issue on GitHub
- **Documentation**: See inline code documentation
- **Logs**: Check `logs/` directory for detailed error information

---

## 🎓 Citation

If you use this pipeline in your research or project, please cite:



---

**Built with ❤️ for enterprise document processing**
