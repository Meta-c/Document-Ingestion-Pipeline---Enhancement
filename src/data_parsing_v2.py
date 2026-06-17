"""
Document Parser Module
 
This module provides a professional document parsing solution with OCR capabilities and optional
image description generation using Watsonx AI. It supports PDF document processing, and excel sheets with
configurable OCR methods and document element handling.
"""
 
import os
import json
import re
import requests
import logging
import pdfplumber
from pathlib import Path
from typing import Tuple, Optional, Dict, Any, List, Union
from copy import deepcopy

from docling_core.types.doc import PictureItem, TableItem, DoclingDocument
from docling.datamodel.base_models import InputFormat, QualityGrade
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc.document import DocItemLabel, NodeItem, TextItem
from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions


# Configure environment variables
os.environ["DOCLING_ALLOW_EXTERNAL_PLUGINS"] = "1"

from docling_surya import SuryaOcrOptions
 
from docling.datamodel.pipeline_options import (
    PdfPipelineOptions,
    PictureDescriptionApiOptions,
    TableFormerMode,
    EasyOcrOptions,
    TesseractOcrOptions,
    TesseractCliOcrOptions
)
 
from postprocessing.table_merging import merge_split_tables
  
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_DATASETS_OFFLINE"] = "1"
os.environ["HF_HOME"] = r"E:\Aser\IBM GenAI Assistant Phase 2\Models\Docling Models"
# os.environ["SURYA_OFFLINE"] = "1"
# os.environ["SURYA_DISABLE_DOWNLOADS"] = "1"
# os.environ["MODEL_CACHE_DIR"] = "E:/Aser/IBM GenAI Assistant Phase 2/Models/Docling Models/SuryaOcr"



class DocumentParser:
 
    """
    A professional document parser with OCR and AI-powered image description capabilities.
 
    This class provides functionality to parse PDF documents, extract text using OCR,
    process tables, and optionally generate descriptions for images using Watsonx AI.
 
    Attributes:
        api_key (str): IBM Cloud API key for Watsonx AI services
        project_id (str): Watsonx AI project ID
        watsonx_ai_url (str): Base URL for Watsonx AI API
        include_image (bool): Flag to enable/disable image description generation
        doc_converter (DocumentConverter): Document converter instance for processing
    """
 
    def __init__(self, ocr_method: str, wx_ai_api_key: str, wx_ai_project_id: str,
                 wx_ai_url: str, include_image: bool = False) -> None:
                 
        """
        Initialize the DocumentParser with configuration options.
 
        Args:
            ocr_method (str): OCR method to use ("EasyOCR" or "TesserOCR")
            wx_ai_api_key (str): IBM Cloud API key for Watsonx AI services
            wx_ai_project_id (str): Watsonx AI project ID
            wx_ai_url (str): Base URL for Watsonx AI API
            include_image (bool, optional): Enable image description generation. Defaults to False.
 
        Raises:
            ValueError: If an invalid OCR method is provided
        """
 
        self.api_key =  wx_ai_api_key
        self.project_id =  wx_ai_project_id
        self.watsonx_ai_url = wx_ai_url
        self.include_image = include_image
 
        # Configure pipeline options for document processing
        artifacts_path= "E:/Aser/IBM GenAI Assistant Phase 2/Models/Docling Models"

        if ocr_method == "SuryaOCR":
            if True:
                
                os.environ["MODEL_CACHE_DIR"] = "E:/Aser/IBM GenAI Assistant Phase 2/Models/Docling Models/SuryaOcr"

                ocr_options = SuryaOcrOptions(
                    lang=["en", "ar"],
                    force_full_page_ocr=True,
                    download_enabled=False
                    # artifacts_path="E:/Aser/IBM GenAI Assistant Phase 2/Models/Docling Models/SuryaOcr"
                    # model_storage_directory="E:/Aser/IBM GenAI Assistant Phase 2/Models/Docling Models/SuryaOcr"
                )
                self.ocr_options = ocr_options
               
                # Create pipeline WITH Surya OCR options
                pipeline_options = PdfPipelineOptions(
                    do_table_structure=True,
                    artifacts_path=artifacts_path,
                    do_ocr=True,
                    ocr_options=ocr_options,
                    ocr_model ="Suryaocr",
                    allow_external_plugins=True
                )
                logging.info("Using SuryaOCR for document processing")
            else:
                raise ValueError("SuryaOCR selected but docling-surya not installed. Install with: pip install docling-surya")

       
        elif ocr_method == "EasyOCR":
            self.ocr_options = EasyOcrOptions(force_full_page_ocr=True)
            pipeline_options = PdfPipelineOptions(
                do_table_structure=True,
                artifacts_path=artifacts_path
            )
            logging.info("Using EasyOCR for document processing")
 
        elif ocr_method == "TesserOCR":
            self.ocr_options = TesseractCliOcrOptions(force_full_page_ocr=True, lang=["auto"])
            pipeline_options = PdfPipelineOptions(
                do_table_structure=True,
                artifacts_path=artifacts_path
            )
            logging.info("Using TesseractOCR for document processing")
 
        elif ocr_method == "NoOCR":
            pipeline_options = PdfPipelineOptions(
                do_table_structure=True,
                artifacts_path=artifacts_path,
                do_ocr=False
            )
            logging.info("OCR disabled - processing text-based documents only")
 
        else:
            raise ValueError(f"Unsupported OCR method: {ocr_method}. Choose 'SuryaOCR', 'EasyOCR', 'TesserOCR', or 'NoOCR'")
 
        # Set table processing options
        pipeline_options.table_structure_options.mode = TableFormerMode.ACCURATE
        pipeline_options.table_structure_options.do_cell_matching = True
 
        # Set the accelerator options
        cpu_count = os.cpu_count() or 4
        num_thread = min(cpu_count*2, 8)
        accelerator_options = AcceleratorOptions(
            num_threads = num_thread, device=AcceleratorDevice.CPU
        )
        pipeline_options.accelerator_options = accelerator_options
       
        # Configure image description if enabled
        if self.include_image:
            pipeline_options.enable_remote_services=True
            pipeline_options.do_picture_description = True
            pipeline_options.picture_description_options = self.watsonx_vlm_options()
       
        self.pipeline_options = pipeline_options
  
       
 
    def _get_iam_access_token(self, api_key: str) -> str:
        """
        Retrieve IAM access token using IBM Cloud API key.
 
        Args:
            api_key (str): IBM Cloud API key
 
        Returns:
            str: IAM access token
 
        Raises:
            requests.HTTPError: If the token request fails
            KeyError: If the response doesn't contain access token
        """
        try:
            res = requests.post(
                url="https://iam.cloud.ibm.com/identity/token",
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data=f"grant_type=urn:ibm:params:oauth:grant-type:apikey&apikey={api_key}",
                timeout=30
            )
            res.raise_for_status()
            api_out = res.json()
            logging.debug("Successfully retrieved IAM access token")
            return api_out["access_token"]
        except requests.exceptions.RequestException as e:
            logging.error(f"Failed to retrieve IAM access token: {str(e)}")
            raise
        except KeyError as e:
            logging.error("Access token not found in IAM response")
            raise
   
    def watsonx_vlm_options(self, vision_model : str = "meta-llama/llama-3-2-90b-vision-instruct", max_tokens : int = 500) -> PictureDescriptionApiOptions:
        """
        Configure options for Watsonx Visual Language Model (VLM) image description.
 
        Returns:
            PictureDescriptionApiOptions: Configured options for image description API
 
        Raises:
            Exception: If IAM token retrieval fails
        """
        try:
            options = PictureDescriptionApiOptions(
                url= self.watsonx_ai_url + "/ml/v1/text/chat?version=2023-05-29",
                params=dict(
                    model_id = vision_model,
                    project_id = self.project_id,
                    parameters=dict(
                        max_new_tokens = max_tokens,
                    ),
                ),
                headers={
                    "Authorization": "Bearer " + self._get_iam_access_token(api_key=self.api_key),
                },
                prompt="Describe the image in three sentences. Be consise and accurate.",
                timeout=60,
            )
 
            return options
        except Exception as e:
            logging.error(f"Failed to configure Watsonx VLM options: {str(e)}")
            raise
       
    def _process_image_items(self, doc: DoclingDocument) -> None:
        """
        Process image items in the document, replacing them with descriptive text items.
 
        Args:
            doc: The document object containing items to process
 
        Note:
            Modifies the document in-place by replacing PictureItems with TextItems
        """
        try:
            # Create a list of items to process first to avoid modifying while iterating
            images_to_process = [(element, level) for element, level in doc.iterate_items()
                                if isinstance(element, PictureItem)]
 
            for element, _level in images_to_process:
                items = [item for item, lev in doc.iterate_items()]
                try:
                    caption = element.caption_text(doc=doc)
                    text = f"Picture {element.self_ref}\n\n"
                    text += f"**Caption:** {caption}\n\n"
                   
                    # Add annotations if present
                    annotations = element.annotations
                    if annotations:
                        text += "**Annotations:**\n"
                        for annotation in annotations:
                            text += f"- {annotation}\n"
                    else:
                        text += "**Annotations:** None\n\n"
 
                    # Create new text item to replace the image
                    new_text_item = TextItem(
                        self_ref=f"{element.self_ref}_desc",
                        parent=element.parent,
                        prov=element.prov,
                        label=DocItemLabel.TEXT,
                        orig=text,
                        text=text
                    )
 
                    # Verify the element exists in the document before replacing
                    if element in items:
                        doc.replace_item(new_item=new_text_item, old_item=element)
                        logging.debug(f"Replaced image {element.self_ref} with text description")
                    else:
                        logging.warning(f"Item {element.self_ref} not found in document, skipping replacement")
                       
                except Exception as e:
                    logging.error(f"Error processing item {element.self_ref}: {str(e)}")
                    continue
        except Exception as e:
            logging.error(f"Error processing image items: {str(e)}")
            raise
 
 
 
    def _is_format_table(self, table_item: TableItem) -> bool:
        """Detect if table is a format/metadata table"""
        if not hasattr(table_item, 'data') or not hasattr(table_item.data, 'grid'):
            return False
       
        all_text = []
        for row in table_item.data.grid:
            for cell in row:
                if hasattr(cell, 'text') and cell.text:
                    all_text.append(str(cell.text).strip().lower())
       
        if not all_text:
            return False
       
        combined = ' '.join(all_text)
        format_indicators = ['xxx-xxx', 'vx_[month]', '[date version', 'procedure owner:', 'policy owner:',
                           'approving authority:', 'effective date:', '[month][year]', 'next review date:', 'approved by:', 'applicable to:', 'responsible executive:']
       
        indicator_count = sum(1 for ind in format_indicators if ind in combined)
        if indicator_count >= 2:
            return True
       
        # Check for repetitive content
        if len(all_text) >= 4:
            unique = set(all_text)
            if len(unique) <= 2:
                return True
       
        return False
 
    def _is_non_content_item(self, item) -> bool:
        """Check if item should be removed (headers, footers, TOC, images, format tables, page numbers)"""
        if not hasattr(item, 'label'):
            return False
       
        # Docling-detected non-content
        non_content_labels = {
            DocItemLabel.PAGE_HEADER,
            DocItemLabel.DOCUMENT_INDEX,  # Handles TOC
            DocItemLabel.PICTURE,
            DocItemLabel.PAGE_FOOTER,
            DocItemLabel.FOOTNOTE
        }
       
        if item.label in non_content_labels:
            return True
        
        # PAGE_FOOTER: Only remove if it's truly repetitive footer content
        # Don't remove if it contains substantial content (like bullet points)
        #if item.label == DocItemLabel.FOOTNOTE or item.label == DocItemLabel.PAGE_FOOTER:
            if hasattr(item, 'text'):
                text = str(item.text).strip()
                # Keep if it contains ANY list markers or substantial content
                # Check for bullet points, dashes, numbers at start
                if (len(text) > 20 or
                    any(marker in text for marker in ['•', '●', '○', '■', '□']) or
                    any(text.startswith(marker) for marker in ['-', '*', '1.', '2.', '3.', '4.', '5.', '6.', '7.', '8.', '9.']) or
                    text[0].isdigit() if text else False):
                    return False  # Keep this item, it's likely real content
            return True  # Remove short footnotes and footers
       
        # Format tables (not detected by Docling labels)
        if item.label == DocItemLabel.TABLE and self._is_format_table(item):
            return True
        

       
        # Standalone page numbers (not detected by Docling labels)
        if item.label == DocItemLabel.TEXT and hasattr(item, 'text'):
            text = str(item.text).strip().lower()
            if text.isdigit() and len(text) <= 3:
                return True
            if 'page' in text and ('of' in text or '-' in text):
                return True
       
        return False
    
 
    def _clean_formatting_artifacts(self, item):
        """Remove HTML/LaTeX formatting artifacts from OCR output (text or table)"""
        # If it's a string, clean it directly
        if isinstance(item, str):
            text = item
            text = re.sub(r'</?[bui]>', '', text)
            text = re.sub(r'<math>\\bullet</math>', '•', text)
            text = re.sub(r'<math>\\blacktriangle</math>', '▲', text)
            text = re.sub(r'<math>.*?</math>', '', text)
            text = re.sub(r'<[^>]+>', '', text)
            # clean repeat pattern of \_\_\_ ... dure to pdf layout horizontal lines
            text = re.sub(r'(?:\\_){10,}', '', text)
            return text
       
        # If it's a TableItem, clean all cells
        elif isinstance(item, TableItem):
            if hasattr(item, 'data') and hasattr(item.data, 'grid') and item.data.grid:
                for row in item.data.grid:
                    for cell in row:
                        if hasattr(cell, 'text') and cell.text:
                            cell.text = self._clean_formatting_artifacts(cell.text)
            return item
       
        # Return unchanged if unknown type
        else:
            return item

 
    def _clean_document_items(self, doc: DoclingDocument) -> None:
        """
        Remove unwanted items from the document (headers, footers, images, TOC, format tables).
        Clean formatting artifacts from remaining text.
 
        Args:
            doc: The document object to clean
 
        Note:
            Modifies the document in-place by removing specified items
        """
        try:
            # Remove non-content items
            items_to_delete = [
                (element, level) for element, level in doc.iterate_items()
                if self._is_non_content_item(element)
            ]
           
            for element, _level in items_to_delete:
                # Enhanced logging with item details
                try:
                    item_label = getattr(element, 'label', 'UNKNOWN')
                    item_text = str(getattr(element, 'text', 'NO_TEXT'))[:100]
                    item_ref = getattr(element, 'self_ref', 'NO_REF')
                   
                    logging.info(f"REMOVING ITEM - Ref: {item_ref} | Label: {item_label} | Text Preview: {item_text}")
                except Exception:
                    logging.info(f"REMOVING ITEM - (details unavailable)")
               
                doc.delete_items(node_items=[element])
           
            logging.info(f"Total items removed: {len(items_to_delete)}")
           
            # Clean formatting artifacts from remaining text items and tables
            for item, _ in doc.iterate_items():
                try:
                    # Clean text items
                    if hasattr(item, 'text'):
                        item_text = getattr(item, 'text', None)
                        if item_text:
                            original_text = str(item_text)
                            cleaned_text = self._clean_formatting_artifacts(original_text)
                            if cleaned_text != original_text:
                                item.text = cleaned_text
                   
                    # Clean table items
                    if isinstance(item, TableItem):
                        self._clean_formatting_artifacts(item)
                       
                except Exception:
                    pass  # Skip items that can't be cleaned
 
        except Exception as e:
            logging.error(f"Error cleaning document items: {str(e)}")
            raise
 
    def check_ocr_needed(self, pdf_path, pages_to_check=10, min_chars=200):
        """
        Determine if OCR is needed for a PDF. Renamed from _is_native_pdf_en.
       
        Checks first N pages for extractable text. Returns True (use OCR) if:
        - PDF is scanned (no extractable text)
        - PDF has dual-language content (Arabic + English) for better extraction
        - PDF is corrupted/malformed
       
        Returns False (no OCR) if PDF is text-based with single language.
       
        Args:
            pdf_path: Path to PDF file
            pages_to_check: Number of pages to check (default: 10)
            min_chars: Minimum characters to consider as text-based (default: 200)
        """
        try:
            with pdfplumber.open(pdf_path) as pdf:
                # Get actual number of pages and use minimum to avoid index errors
                total_pages = len(pdf.pages)
                pages_to_analyze = min(total_pages, pages_to_check)
               
                logging.info(f"PDF has {total_pages} pages, checking first {pages_to_analyze} pages")
               
                # Track if we found text
                has_text = False
               
                # Check pages for extractable text
                for page in pdf.pages[:pages_to_analyze]:
                    text = page.extract_text() or ""
                    clean = text.strip()
                   
                    if len(clean) >= min_chars and any(c.isalpha() for c in clean):
                        # Found text - mark as text-based PDF
                        has_text = True
                        break
               
                # Step 1: If scanned (no text), use OCR
                if not has_text:
                    logging.info(f"Scanned PDF detected (no readable text): {pdf_path}")
                    return True
               
                # Step 2: If text-based, check language across all pages
                has_arabic = False
                has_english = False
               
                # Safe English check with error handling for invalid characters
                def is_ascii_alpha(c):
                    try:
                        return c.isalpha() and ord(c) < 128
                    except (ValueError, OverflowError):
                        return False
               
                # Check all pages for language content
                for page in pdf.pages[:pages_to_analyze]:
                    # Extract text from page
                    text = page.extract_text() or ""
                    clean = text.strip()
                   
                    # Also extract text from tables
                    tables = page.extract_tables()
                    table_text = ""
                    if tables:
                        for table in tables:
                            for row in table:
                                if row:
                                    table_text += " ".join(str(cell) for cell in row if cell) + " "
                   
                    # Combine text and table content
                    combined_text = clean + " " + table_text
                   
                    # Check for Arabic
                    if not has_arabic:
                        has_arabic = any('\u0600' <= c <= '\u06FF' for c in combined_text)
                   
                    # Check for English
                    if not has_english:
                        has_english = any(is_ascii_alpha(c) for c in combined_text)
                   
                    # If we found both, no need to check more pages
                    if has_arabic and has_english:
                        break
               
                # Debug logging
                logging.debug(f"Language detection - Arabic: {has_arabic}, English: {has_english}")
               
                # Dual-language: use OCR for better extraction
                if has_arabic and has_english:
                    logging.info(f"Dual-language PDF detected: {pdf_path}")
                    return True
               
                # Single language text-based: no OCR needed
                logging.info(f"Text-based PDF detected (Arabic: {has_arabic}, English: {has_english}): {pdf_path}")
                return False
               
        except Exception as e:
            # Step 3: If corrupted/malformed, non-PDF default to OCR
            logging.info(f"Could not analyze PDF, Malformed or non-PDF format. Defaulting to OCR: {e}")
            return True
  
   
    def parse_document(self, filename: str) -> Tuple[DoclingDocument, str, str]:
 
        """
        Parse the specified document and return processed content.
 
        Args:
            filename (Union[str, Path]): Path to the document file to parse
 
        Returns:
            Tuple[Any, str]: A tuple containing:
                - The processed document object
                - The document content in Markdown format
 
        Raises:
            FileNotFoundError: If the specified file doesn't exist
            ValueError: If document processing fails
        """
 
        try:
            # Verify file exists
            if not os.path.exists(filename):
                raise FileNotFoundError(f"Document file not found: {filename}")
 
            logging.info("\n" + "="*60)
            logging.info(f'Parsing document: {filename}')
 
            # check if the pdf document is native or scanned:
            file_type = os.path.splitext(os.path.basename(filename))[1].lower()
           
            # Check if OCR is needed (renamed from _is_native_pdf_en)
            if file_type == ".pdf":
                needs_ocr = self.check_ocr_needed(filename)
                if needs_ocr and hasattr(self, 'ocr_options'):
                    self.pipeline_options.do_ocr = True
                    self.pipeline_options.ocr_options = self.ocr_options
                    logging.info(f"OCR enabled for: {filename}")
                else:
                    self.pipeline_options.do_ocr = False
                    logging.info(f"OCR disabled for: {filename}")
            elif file_type == ".html":
                self.pipeline_options.do_ocr = False
                logging.info(f"HTML file, OCR disabled: {filename}")
            else:
                # Non-PDF/HTML files (images, DOCX, etc.) require OCR
                if hasattr(self, 'ocr_options'):
                    self.pipeline_options.do_ocr = True
                    self.pipeline_options.ocr_options = self.ocr_options
                    logging.info(f"Non-PDF/HTML file, OCR enabled: {filename}")
                else:
                    raise ValueError(f"OCR is required for file type {file_type}, but NoOCR was selected. Please configure an OCR method (SuryaOCR, EasyOCR, or TesserOCR).")
           
            # Initialize document converter with configured options
            doc_converter = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(
                        pipeline_options=self.pipeline_options,
                    )
                }
            )
 
            # Convert the document
            result = doc_converter.convert(filename)
            doc = result.document
 
            ## Check document conversion score
            mean_score = result.confidence.mean_grade
            low_score = result.confidence.low_grade
            logging.info(f"Document Preprocessing mean score is {str(mean_score)} and low score is {str(low_score)}")
            if (mean_score != QualityGrade.EXCELLENT and low_score != QualityGrade.EXCELLENT) and file_type in [".pdf", '.docx', '.pptx']:
                return doc, "", "Rejected"        
                       
 
            # Process images
            if self.include_image:
                self._process_image_items(doc)
           
 
            # clean document from any out of context element
            self._clean_document_items(doc)
 
 
            # Postprocessing for tables across multiple pages
            merge_split_tables(doc=doc)
 
            # Export to Markdown
            markdown_document = doc.export_to_markdown(compact_tables=True)
 
            logging.info(f'Successfully processed document: {filename}')
            return doc, markdown_document, "Accepted"
 
        except Exception as e:
            logging.error(f"Failed to parse document {filename}: {str(e)}")
            raise