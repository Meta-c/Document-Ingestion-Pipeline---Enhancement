"""
Document Processing Pipeline Main Module

This script orchestrates the complete document processing pipeline:
1. Parsing documents using OCR and AI-powered image description
2. Chunking documents into semantically meaningful pieces
3. Loading processed content into IBM Watson Discovery

The pipeline handles source documents and supports multiple processing configurations.
"""

import os
import json
import logging
import pandas as pd
from pathlib import Path
from logging.handlers import RotatingFileHandler
from datetime import datetime
from dotenv import load_dotenv
from typing import List, Optional, Tuple, Union
import shutil

from data_parsing_v2 import DocumentParser
from data_chunking import DocumentChunker
from wd_uploading import DiscoveryLoader


class DocumentProcessingPipeline:
    """
    Main document processing pipeline class.

    Attributes:
        config (dict): Pipeline configuration parameters
    """
    DEFAULT_CONFIG_PATH = "config/parameters.json"
    LOGS_DIR = "logs"
    MAX_LOG_SIZE = 1024 * 1024  # 1MB
    LOG_BACKUP_COUNT = 5


    def __init__(self) -> None:
        """Initialize the pipeline and load configuration."""
        self._setup_logging()
        self._load_environment()
        self._load_configuration()
        self._setup_directories()

    def _setup_logging(self) -> None:
        """Configure logging with rotation and timestamped files."""
        try:
            # Create logs directory if it doesn't exist
            Path(self.LOGS_DIR).mkdir(exist_ok=True)
            
            # Generate filename with current timestamp
            timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
            log_filename = f'{self.LOGS_DIR}/app_{timestamp}.log'
            
            # Configure root logger
            logger = logging.getLogger()
            logger.setLevel(logging.INFO)
            
            # Create formatter
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s [%(filename)s:%(lineno)d]',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            
            # Create rotating file handler
            file_handler = RotatingFileHandler(
                log_filename,
                maxBytes=self.MAX_LOG_SIZE,
                backupCount=self.LOG_BACKUP_COUNT,
                encoding='utf-8'
            )
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)

            logging.info("Logging system initialized successfully")
        except Exception as e:
            print(f"Failed to initialize logging: {str(e)}")
            raise

    def _load_environment(self) -> None:
        """Load environment variables from .env file."""
        try:
            load_dotenv()
            self.wx_ai_api_key = os.environ.get("WX_API_KEY")
            self.wx_ai_project_id = os.environ.get("WX_PROJECT_ID")
            self.wx_ai_url = os.environ.get("WX_URL")
            self.wd_bearer_token = os.environ.get('WD_BEARER_TOKEN')
            self.wd_url = os.environ.get("WD_URL")

            if not all([self.wx_ai_api_key, self.wx_ai_project_id, self.wx_ai_url,
                       self.wd_bearer_token, self.wd_url]):
                raise ValueError("Missing required environment variables")

            logging.info("Environment variables loaded successfully")
        except Exception as e:
            logging.error(f"Failed to load environment variables: {str(e)}")
            raise
        
    def _load_configuration(self) -> None:
        """Load pipeline configuration from JSON file."""
        try:
            with open(self.DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as file:
                self.config = json.load(file)

            self.project_name = self.config['wd_project_name']
            self.collection_name = self.config['wd_collection_name']
            self.input_directory = self.config['input_directory']
            self.output_directory = self.config['output_directory']
            self.image_textualization = self.config['image_textualization']
            self.ocr_method = self.config['ocr_method']
            self.chunker_method = self.config['chunker_method']
            self.tokenizer_type_txt = self.config['tokenizer_hybrid_chunk_txt']
            self.tokenizer_max_tokens_txt = self.config['tokenizer_max_tokens_txt']
            self.tokenizer_type_excel = self.config['tokenizer_hybrid_chunk_excel']
            self.tokenizer_max_tokens_excel = self.config['tokenizer_max_tokens_excel']
            self.md_table_serial = self.config['md_table_serial']

            logging.info(f"Configuration loaded from {self.DEFAULT_CONFIG_PATH}")
        except Exception as e:
            logging.error(f"Failed to load configuration: {str(e)}")
            raise

    def _setup_directories(self) -> None:
        """Initialize and validate directory paths."""
        self.input_base_dir = Path(self.input_directory)
        self.output_base_dir = Path(self.output_directory)
        
        if not self.input_base_dir.exists():
            raise FileNotFoundError(f"Input base directory not found: {self.input_base_dir}")
        
        self.output_base_dir.mkdir(parents=True, exist_ok=True)
        logging.info(f"Directory setup complete. Input: {self.input_base_dir}, Output: {self.output_base_dir}")

    def _find_source_documents(self) -> List[Tuple[Path, Path]]:
        """
        Recursively find all source documents in input directory and their relative paths.

        Returns:
            List of tuples (input_path, relative_output_path)
        """
        pdf_files = []
        for root, _, files in os.walk(self.input_base_dir):
            root_path = Path(root)
            for file in files:
                if file.lower().endswith(('.pdf', '.docx', '.xlsx', '.pptx', '.html', '.md')):
                    input_path = root_path / file
                    # Get relative path from input base to preserve structure
                    rel_path = input_path.relative_to(self.input_base_dir)
                    # Change extension to .txt for output
                    output_path = self.output_base_dir / rel_path.with_suffix('.txt')

                    if output_path.exists():
                         output_size = output_path.stat().st_size
                         if output_size > 100: #Minimum valid file size 100 bytes
                             logging.info(f"Skipping already processed: {input_path}")
                             continue

                    pdf_files.append((input_path, output_path))
        
        logging.info(f"Found {len(pdf_files)} files to process")
        return pdf_files
    
    def _save_transformed_document(self, output_path:  Union[str, Path], content: str) -> None:
        """
        Save processed document to output directory.

        Args:
            output_path (str): generated output Path based on hierarchy
            content (str): Processed document content
        """
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)

            ## write to tmp file first
            temp_path = output_path.with_suffix('.tmp')
            with open(temp_path, "w", encoding="utf-8") as file:
                file.write(content)
            # Atomic rename
            temp_path.replace(output_path)

            logging.info(f"Saved transformed document to {output_path}")
        except Exception as e:
            logging.error(f"Failed to save document {output_path}: {str(e)}")
            raise    

    def _save_rejected_documents(self, input_path: Path, rejection_directory: Path = Path("Rejected Documents")):
        """
        Save the rejected source documents on the specified directory
        Args:
            input_path: original path of the source documents
            rejection_directory: the specified rejection directory
        """        
        logging.info("Document is moved to the rejection directory , its score conversion is under the defined threshold")

        rejected_document_path = self.output_base_dir / rejection_directory

        relative_path = input_path.relative_to(self.input_base_dir)
        dst_path = rejected_document_path / relative_path
        dst_path.parent.mkdir(parents=True, exist_ok=True)

        #Copy source document to the rejection path                
        shutil.copy2(input_path, dst_path)

    def process_documents(self) -> None:
        """Execute the complete document processing pipeline."""
        try:
            logging.info("Starting document processing pipeline")

            # Initialize processing components
            parser = DocumentParser(
                ocr_method=self.ocr_method,
                wx_ai_api_key=self.wx_ai_api_key,
                wx_ai_project_id=self.wx_ai_project_id,
                wx_ai_url=self.wx_ai_url,
                include_image=self.image_textualization
            )
            chunker = DocumentChunker()
            loader = DiscoveryLoader(
                discovery_token=self.wd_bearer_token,
                discovery_url=self.wd_url
            )

            # Process each PDF file found in the directory tree
            for input_path, output_path in self._find_source_documents():
                try:
                    logging.info(f"Processing document: {input_path}")
                    file_type = os.path.splitext(os.path.basename(input_path))[1].lower()

                    # Document parsing stage
                    doc_document, markdown_output, doc_status = parser.parse_document(input_path)

                    if doc_status == "Rejected":
                        self._save_rejected_documents(input_path)
                        continue
                    
                    # Document chunking stage
                    if self.chunker_method == "HybridChunker":
                        chunks = chunker.docling_hybrid_chunker(
                            file_path=input_path,
                            file_type=file_type,
                            docling_document=doc_document,
                            embed_model_id= self.tokenizer_type_excel if file_type==".xlsx" else self.tokenizer_type_txt,
                            max_tokens= self.tokenizer_max_tokens_excel if file_type==".xlsx" else self.tokenizer_max_tokens_txt,
                            min_tokens = 256,
                            md_table_serial = self.md_table_serial
                        )
                    elif self.chunker_method == "MDChunker":
                        chunks = chunker.markdown_header_chunk(
                            file_path = input_path,
                            markdown_content = markdown_output,
                            embed_model_id= self.tokenizer_type_excel if file_type==".xlsx" else self.tokenizer_type_txt,
                            max_tokens= self.tokenizer_max_tokens_excel if file_type==".xlsx" else self.tokenizer_max_tokens_txt,
                            min_tokens = 256
                        )
                    elif self.chunker_method == "RecursiveChunker":
                        chunks = chunker.recursive_chunk(
                            file_path = input_path,
                            markdown_content = markdown_output,
                            chunk_size =  self.tokenizer_max_tokens
                        )
                    else:
                        raise ValueError(f"Unsupported chunker method: {self.chunker_method}. Choose 'HybridChunker' or 'MDChunker' or 'RecursiveChunker'")
                    
                    # save temp chunks in txt file:
                    chunks_text = ""
                    for i ,chunk in enumerate(chunks):
                        chunks_text += "Chunk_index : " + str(i) +"\n" + chunk.content
                        chunks_text += "\n ------------------------------------------------- \n"
                    
                    self._save_transformed_document(output_path.with_stem(output_path.stem + "_chunks"), chunks_text)

                    # Discovery loading stage
                    loader.build_index(
                            project_name=self.project_name,
                            collection_name=self.collection_name,
                            data=chunks,
                            loaded=True
                    )

                    # Save transformed output with preserved directory structure
                    self._save_transformed_document(output_path, markdown_output)


                except Exception as e:
                    logging.error(f"Failed to process document {input_path}: {str(e)}")
                    continue

            logging.info("Document processing pipeline completed successfully")

        except Exception as e: 
            logging.error(f"Pipeline execution failed: {str(e)}")
            raise


def main() -> None:
    """Entry point for the document processing pipeline."""
    try:
        pipeline = DocumentProcessingPipeline()
        pipeline.process_documents()

    except Exception as e:
        logging.critical(f"Fatal error in main execution: {str(e)}")
        raise


if __name__ == '__main__':
    main()
