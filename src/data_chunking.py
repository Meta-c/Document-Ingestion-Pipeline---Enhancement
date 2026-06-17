"""
Document Chunker Module
 
This module provides multiple strategies for chunking documents into smaller, semantically meaningful
pieces with optimization for retrieval quality.
 
Supported Chunking Methods:
1. Hybrid Chunking: Combines semantic and structural approaches using Docling
2. Markdown Header-Based Splitting: Splits content based on markdown headers (h1-h3)
3. Recursive Character-Based Splitting: Splits content using character-based approach
 
All methods support chunk optimization to ensure chunks meet minimum token requirements
for better retrieval performance.
"""
import re
import os
import logging
import pandas as pd
from pathlib import Path
from typing import List, Union
 
from transformers import AutoTokenizer
from docling_core.transforms.serializer.markdown import MarkdownTableSerializer, MarkdownParams
from docling_core.types.doc.document import DoclingDocument
from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
from docling_core.transforms.chunker.hierarchical_chunker import (
    ChunkingDocSerializer,
    ChunkingSerializerProvider,
)
from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
 
from postprocessing.chunking_optimizing import ChunkOptimizer
from models import DocumentChunk
 
 
class MDTableSerializerProvider(ChunkingSerializerProvider):
    """
    Custom serializer provider for markdown tables.
   
    Provides compact table serialization for better chunk readability.
    """
    def get_serializer(self, doc):
        return ChunkingDocSerializer(
            doc=doc,
            table_serializer=MarkdownTableSerializer(),
            params=MarkdownParams(compact_tables=True, image_placeholder="")
        )
 
class DocumentChunker:
    """
    Document chunker with multiple strategies and automatic optimization.
 
    This class provides three main chunking methods, all with built-in optimization
    to ensure chunks meet minimum token requirements for better retrieval quality:
   
    1. Hybrid Chunking: Combines semantic and structural approaches using Docling's
       HybridChunker with automatic small chunk merging
    2. Markdown Header-Based Splitting: Splits content based on markdown headers
       (h1-h3) with optimization
    3. Recursive Character-Based Splitting: Splits content using character-based
       approach with markdown-aware separators
 
    Class Attributes:
        DEFAULT_EMBED_MODEL (str): Default embedding model for tokenization
        DEFAULT_MAX_TOKENS (int): Default maximum tokens per chunk (1024)
        DEFAULT_MIN_TOKENS (int): Default minimum tokens per chunk (256)
        DEFAULT_CHUNK_SIZE (int): Default character chunk size for recursive splitting
        DEFAULT_CHUNK_OVERLAP (int): Default chunk overlap for recursive splitting
   
    All methods return List[DocumentChunk] with unified structure containing:
        - content: The chunk text
        - title: Chunk title or header
        - filename: Source filename
        - location: Source directory
        - metadata: Dict with chunk_index, token_count, and optimization info
    """
    DEFAULT_EMBED_MODEL = "E:/Aser/IBM GenAI Assistant Phase 2/Models/Huggingface Models/jina-embeddings-v3"
    DEFAULT_MAX_TOKENS = 1024
    DEFAULT_MIN_TOKENS = 256
    DEFAULT_CHUNK_SIZE = 1000
    DEFAULT_CHUNK_OVERLAP = 50
 
    def __init__(self):
        """Initialize DocumentChunker."""
        pass
   
    def docling_hybrid_chunker(
        self,
        file_path: Union[str, Path],
        file_type: str,
        docling_document: DoclingDocument,
        embed_model_id: str = DEFAULT_EMBED_MODEL,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        min_tokens: int = DEFAULT_MIN_TOKENS,
        md_table_serial: bool = False
    ) -> List[DocumentChunk]:
        """
        Perform hybrid chunking combining semantic and structural approaches.
 
        Args:
            file_path: Source file path
            file_type: File extension
            docling_document: Docling document object
            embed_model_id: Tokenizer model ID
            max_tokens: Maximum tokens per chunk
            min_tokens: Minimum tokens per chunk (for optimization)
            md_table_serial: Use markdown table serializer
 
        Returns:
            List[DocumentChunk]: List of processed document chunks
        """
        directory = os.path.dirname(file_path)
        filename = os.path.basename(file_path)
 
        logging.info("\n" + "="*60)
        logging.info(f'Starting hybrid chunking process for: {filename}')
 
        try:
            # Initialize tokenizer
            tokenizer = HuggingFaceTokenizer(
                tokenizer=AutoTokenizer.from_pretrained(
                    embed_model_id,
                    fix_mistral_regex=True,
                    trust_remote_code=True
                ),
                max_tokens=max_tokens,
            )
            logging.debug(f"Initialized tokenizer with model: {embed_model_id}")
           
            # Initialize hybrid chunker
            chunker = HybridChunker(
                tokenizer=tokenizer,
                merge_peers=True,
                repeat_table_header=True,
                always_emit_headings=True,
                serializer_provider=(
                    ChunkingSerializerProvider() if not md_table_serial
                    else MDTableSerializerProvider()
                )
            )
 
            # Handle Excel sheet name
            sheet_name = None
            if file_type == '.xlsx':
                xls = pd.ExcelFile(file_path)
                sheet_name = xls.sheet_names[0]
 
            # Prepare raw chunks from docling
            raw_chunks = []
            for chunk in chunker.chunk(dl_doc=docling_document):
                text = chunker.contextualize(chunk=chunk)
                token_count = tokenizer.count_tokens(text)
               
                raw_chunks.append({
                    'text': text,
                    'header': " ".join(list(chunk.meta.headings or "")),
                    'processing_info': {
                        'token_count': token_count
                    },
                    'doc_items': chunk.meta.doc_items
                })
           
            # Apply chunking optimization
            optimizer = ChunkOptimizer(
                tokenizer=tokenizer,
                min_tokens=min_tokens,
                optimal_tokens=max_tokens // 2,
                max_tokens=max_tokens
            )
           
            # Optimize chunks using pre-generated chunks
            processed_chunks = optimizer.optimize(chunks=raw_chunks)
           
            # Convert to DocumentChunk objects
            chunks = []
            for i, chunk in enumerate(processed_chunks):
                chunk_obj = DocumentChunk(
                    content=chunk['text'],
                    title=sheet_name or chunk['header'],
                    filename=str(filename),
                    location=str(directory),
                    metadata={
                        'chunk_index': i,
                        'token_count': chunk['processing_info']['token_count'],
                        'normalized_filename': self._normalize_filename(filename),
                        'optimization_applied': chunk['processing_info'].get('optimization_applied', False),
                        'merged_from_count': chunk['processing_info'].get('merged_from_count', 1)
                    }
                )
                chunks.append(chunk_obj)
 
            logging.info(f'Completed hybrid chunking for {filename}. Generated {len(chunks)} chunks.')
            return chunks
 
        except Exception as e:
            logging.error(f"Hybrid chunking failed for {filename}: {str(e)}")
            raise ValueError(f"Hybrid chunking failed: {str(e)}")
 
    def _normalize_filename(self, filename: str) -> str:
        """
        Normalize filename for metadata storage.
       
        Converts filename to lowercase, removes extension, replaces special
        characters with spaces, and collapses multiple spaces.
       
        Args:
            filename: Original filename
           
        Returns:
            Normalized filename string
        """
        # Get the base name without extension
        base_name = os.path.splitext(os.path.basename(filename))[0]
       
        # Convert to lowercase
        base_name = base_name.lower()
       
        # Replace any non-alphanumeric character with a space
        base_name = re.sub(r'[^a-z0-9]', ' ', base_name)
       
        # Replace multiple spaces with a single space
        base_name = re.sub(r'\s+', ' ', base_name).strip()
       
        return base_name
 
    def markdown_header_chunk(
        self,
        file_path: Union[str, Path],
        markdown_content: str,
        embed_model_id: str = DEFAULT_EMBED_MODEL,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        min_tokens: int = DEFAULT_MIN_TOKENS
    ) -> List[DocumentChunk]:
        """
        Split markdown content based on headers (h1-h3) with optimization.
 
        Args:
            file_path: Source file path
            markdown_content: Markdown formatted content
            embed_model_id: Tokenizer model ID (default: class DEFAULT_EMBED_MODEL)
            max_tokens: Maximum tokens per chunk (default: class DEFAULT_MAX_TOKENS)
            min_tokens: Minimum tokens per chunk for optimization (default: class DEFAULT_MIN_TOKENS)
 
        Returns:
            List[DocumentChunk]: List of optimized chunks split by headers
 
        Raises:
            ValueError: If splitting fails
        """
        directory = os.path.dirname(file_path)
        filename = os.path.basename(file_path)
 
        logging.info(f'Starting markdown header chunking process for: {filename}')
       
        try:
            # Define headers to split on
            headers_to_split_on = [
                ("#", "Header 1"),
                ("##", "Header 2"),
                ("###", "Header 3"),
            ]
 
            # Initialize splitter
            markdown_splitter = MarkdownHeaderTextSplitter(
                headers_to_split_on=headers_to_split_on,
                strip_headers=False
            )
 
            # Split document
            splits = markdown_splitter.split_text(markdown_content)
 
            # Initialize tokenizer
            tokenizer = HuggingFaceTokenizer(
                tokenizer=AutoTokenizer.from_pretrained(
                    embed_model_id,
                    fix_mistral_regex=True,
                    trust_remote_code=True
                ),
                max_tokens=max_tokens,
            )
            logging.debug(f"Initialized tokenizer with model: {embed_model_id}")
 
            # Prepare chunks for optimization
            raw_chunks = []
            for i, split in enumerate(splits):
                try:
                    # Build hierarchical title
                    title_parts = []
                    for level in ["Header 1", "Header 2", "Header 3"]:
                        if level in split.metadata:
                            title_parts.append(split.metadata[level])
 
                    header = " > ".join(title_parts) if title_parts else ""
                    token_count = tokenizer.count_tokens(split.page_content)
 
                    raw_chunks.append({
                        'text': split.page_content,
                        'header': header,
                        'processing_info': {
                            'token_count': token_count
                        },
                        'doc_items': []
                    })
 
                except Exception as e:
                    logging.warning(f"Error processing header split {i}: {str(e)}")
                    continue
 
            # Apply chunking optimization
            optimizer = ChunkOptimizer(
                tokenizer=tokenizer,
                min_tokens=min_tokens,
                optimal_tokens=max_tokens // 2,
                max_tokens=max_tokens
            )
           
            # Optimize chunks using pre-generated chunks
            processed_chunks = optimizer.optimize(chunks=raw_chunks)
           
            # Convert to DocumentChunk objects
            chunks = []
            for i, chunk in enumerate(processed_chunks):
                chunk_obj = DocumentChunk(
                    content=chunk['text'],
                    title=chunk['header'] or os.path.splitext(filename)[0],
                    filename=str(filename),
                    location=str(directory),
                    metadata={
                        'chunk_index': i,
                        'token_count': chunk['processing_info']['token_count'],
                        'normalized_filename': self._normalize_filename(filename),
                        'optimization_applied': chunk['processing_info'].get('optimization_applied', False),
                        'merged_from_count': chunk['processing_info'].get('merged_from_count', 1)
                    }
                )
                chunks.append(chunk_obj)
 
            logging.info(f'Markdown header splitting completed for {filename}. Generated {len(chunks)} chunks.')
            return chunks
 
        except Exception as e:
            logging.error(f"Markdown header splitting failed for {filename}: {str(e)}")
            raise ValueError(f"Markdown header splitting failed: {str(e)}")
   
   
    def recursive_chunk(
        self,
        file_path: Union[str, Path],
        markdown_content: str,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = DEFAULT_CHUNK_OVERLAP
    ) -> List[DocumentChunk]:
        """
        Split content recursively using character-based approach with markdown awareness.
       
        Uses markdown-specific separators to preserve document structure while
        splitting into chunks of specified size.
 
        Args:
            file_path: Source file path
            markdown_content: Content to split
            chunk_size: Maximum chunk size in characters (default: 1000)
            chunk_overlap: Chunk overlap in characters (default: 50)
 
        Returns:
            List[DocumentChunk]: List of recursively split chunks
 
        Raises:
            ValueError: If splitting fails
        """
        directory = os.path.dirname(file_path)
        filename = os.path.basename(file_path)
 
        logging.info(f'Starting recursive chunking process for: {filename}')
 
        try:
            # Define markdown-specific separators (in priority order)
            markdown_separators = [
                "\n#{1,6} ",      # Headers
                "```\n",          # Code blocks
                "\n\\*\\*\\*+\n", # Horizontal rules (asterisks)
                "\n---+\n",       # Horizontal rules (dashes)
                "\n___+\n",       # Horizontal rules (underscores)
                "\n\n",           # Paragraph breaks
                "\n",             # Line breaks
                " ",              # Spaces
                "",               # Characters
            ]
 
            # Initialize splitter
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                add_start_index=True,
                strip_whitespace=True,
                separators=markdown_separators,
            )
 
            # Split document
            docs = text_splitter.create_documents([markdown_content])
            chunks = []
 
            for i, doc in enumerate(docs):
                try:
                    # Create chunk object
                    chunk_obj = DocumentChunk(
                        filename=str(filename),
                        title=f"Section {doc.metadata.get('start_index', 0)}",
                        content=doc.page_content,
                        location=str(directory),
                        metadata={
                            'chunk_index': i,
                            'start_index': doc.metadata.get('start_index', 0),
                            'char_count': len(doc.page_content)
                        }
                    )
                    chunks.append(chunk_obj)
                    logging.debug(f"Created recursive chunk {i} with {len(doc.page_content)} characters")
 
                except Exception as e:
                    logging.warning(f"Error processing recursive chunk {i}: {str(e)}")
                    continue
 
            logging.info(f'Recursive splitting completed for {filename}. Generated {len(chunks)} chunks.')
            return chunks
 
        except Exception as e:
            logging.error(f"Recursive splitting failed for {filename}: {str(e)}")
            raise ValueError(f"Recursive splitting failed: {str(e)}")