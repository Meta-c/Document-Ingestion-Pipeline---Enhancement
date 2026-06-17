from docling_core.types.doc.document import PictureItem, TableItem, DoclingDocument, TableCell, TextItem
from docling_core.types.doc.labels import DocItemLabel
 
### TABLE ACROSS PAGE BREAK:
 
## Final version which check if the tables positioned at the page break
 
def merge_split_tables(doc: DoclingDocument) -> None:
    """
    Merge tables that are split across page breaks.
   
    Only merges tables that are physically at the end of one page and beginning of the next page.
    Merge criteria:
    1. Same column names and same number of columns, OR
    2. Next table has no column headers (indicating continuation)
   
    Args:
        doc: DoclingDocument object containing the parsed document
    """    
    # Collect all tables with their metadata and position on page
    tables_info = []
    for element, level in doc.iterate_items():
        if isinstance(element, TableItem):
            # Get position information if available
            bbox = element.prov[0].bbox if element.prov and hasattr(element.prov[0], 'bbox') else None
            page_no = element.prov[0].page_no if element.prov else None
           
            # Get bounding box coordinates
            # bbox typically has: l (left), t (top), r (right), b (bottom)
            if bbox:
                top = int(bbox.t) if hasattr(bbox, 't') else None
                bottom = int(bbox.b) if hasattr(bbox, 'b') else None
            else:
                top = None
                bottom = None
           
            tables_info.append({
                'element': element,
                'page': page_no,
                'bbox': bbox,
                'top': top,
                'bottom': bottom,
                'self_ref': element.self_ref,
                'data': element.data
            })
   
    if len(tables_info) < 2:
        print("Less than 2 tables found. No merging needed.")
        return
   
    # Sort tables by page number
    tables_info.sort(key=lambda x: x['page'] if x['page'] is not None else float('inf'))
   
    # Get page dimensions to determine thresholds
    # Typical PDF page height is around 792 points (for letter size)
    # We'll use relative thresholds: top 20% and bottom 20% of page
    PAGE_HEIGHT_ESTIMATE = 792  # Standard letter size in points
    TOP_THRESHOLD_RATIO = 0.80  # Top 20% of page
    BOTTOM_THRESHOLD_RATIO = 0.20  # Bottom 20% (i.e., last 20%)
   
    # Track tables to merge and tables to delete
    tables_to_merge = []
    tables_to_delete = []
   
    # Check consecutive pages for tables to merge
    for i in range(len(tables_info) - 1):
        current_table = tables_info[i]
        next_table = tables_info[i + 1]
       
        current_page = current_table['page']
        next_page = next_table['page']
       
        # Only consider tables on consecutive pages
        if next_page is None or current_page is None or next_page - current_page != 1:
            continue
       
        # Check if current table is physically at the END of its page (near bottom)
        current_bottom = current_table['bottom']
        if current_bottom is None:
            print(f"  Skipping: No position info for table on page {current_page}")
            continue
       
        # In PDF coordinates, higher values are typically at the bottom
        # Check if table's bottom is in the lower portion of the page
        is_at_page_end = current_bottom <= (PAGE_HEIGHT_ESTIMATE * BOTTOM_THRESHOLD_RATIO)
       
        # Check if next table is physically at the BEGINNING of its page (near top)
        next_top = next_table['top']
        if next_top is None:
            print(f"  Skipping: No position info for table on page {next_page}")
            continue
       
        # Check if table's top is in the upper portion of the page
        is_at_page_start = next_top >= (PAGE_HEIGHT_ESTIMATE * TOP_THRESHOLD_RATIO)
       
        if not is_at_page_end:
            print(f"  Skipping: Table on page {current_page} not at page end (bottom={current_bottom:.1f})")
            continue
       
        if not is_at_page_start:
            print(f"  Skipping: Table on page {next_page} not at page start (top={next_top:.1f})")
            continue
       
        print(f"\n  Checking merge: Page {current_page} (at end, bottom={current_bottom:.1f}) -> Page {next_page} (at start, top={next_top:.1f})")
       
        # Check if tables should be merged based on criteria
        if should_merge_tables_strict(current_table, next_table):
            # Check if already in a merge group
            found_group = False
            for merge_group in tables_to_merge:
                if current_table in merge_group:
                    merge_group.append(next_table)
                    found_group = True
                    break
           
            if not found_group:
                tables_to_merge.append([current_table, next_table])
           
            tables_to_delete.append(next_table)
   
    # Perform the merging
    for merge_group in tables_to_merge:
        merge_table_group(doc, merge_group)
   
    # Delete the merged tables (keep only the first one which now contains all data)
    for table_info in tables_to_delete:
        try:
            doc.delete_items(node_items=[table_info['element']])
            print(f"  Deleted merged table from page {table_info['page']}")
        except Exception as e:
            print(f"  Error deleting table: {str(e)}")
   
    print(f"\n✓ Merged {len(tables_to_merge)} table groups")
 
 
def get_cell_text_from_grid(grid, row_idx, col_idx):
    """Extract text from a grid cell, handling different cell types."""
    try:
        cell = grid[row_idx][col_idx]
       
        # If cell is a TableCell object, get its text
        if hasattr(cell, 'text'):
            return cell.text
        # If cell is already a string
        elif isinstance(cell, str):
            return cell
        # Otherwise convert to string
        else:
            return str(cell) if cell is not None else ""
    except (IndexError, AttributeError):
        return ""
 
 
def has_column_headers(table_data):
    """
    Check if a table has column headers.
    A table has headers if the first row cells are marked as col_header=True
    or if the first row contains distinct text that looks like headers.
    """
    try:
        # Check if any cell in first row is marked as column header
        for cell in table_data.table_cells:
            if cell.start_row_offset_idx == 0 and cell.column_header:
                return True
 
        return False
       
    except Exception as e:
        print(f"  Warning: Error checking headers: {str(e)}")
        return True  # Assume has headers if we can't determine
 
 
def should_merge_tables_strict(table1_info: dict, table2_info: dict) -> bool:
    """
    Determine if two tables should be merged based on strict criteria:
    1. Same column names and same number of columns, OR
    2. Next table has no column headers (indicating continuation)
   
    Args:
        table1_info: Dictionary containing first table information
        table2_info: Dictionary containing second table information
   
    Returns:
        bool: True if tables should be merged, False otherwise
    """
    try:
        data1 = table1_info['data']
        data2 = table2_info['data']
       
        if not data1 or not data2:
            return False
       
        # Get grid data
        grid1 = data1.grid
        grid2 = data2.grid
       
        if not grid1 or not grid2:
            return False
       
        # Check if tables have the same number of columns
        num_cols1 = len(grid1[0]) if grid1 else 0
        num_cols2 = len(grid2[0]) if grid2 else 0
       
        if num_cols1 != num_cols2 or num_cols1 == 0:
            print(f"    ✗ Column count mismatch: {num_cols1} vs {num_cols2}")
            return False
       
        # Criterion 2: Check if second table has no column headers
        table2_has_headers = has_column_headers(data2)
        if not table2_has_headers:
            print(f"    ✓ Table on page {table2_info['page']} has no headers - merging as continuation")
            return True
       
        # Criterion 1: Check if column names match
        if len(grid1) > 0 and len(grid2) > 0:
            # Get first row of both tables (headers)
            headers1 = [get_cell_text_from_grid(grid1, 0, col).strip().lower() for col in range(num_cols1)]
            headers2 = [get_cell_text_from_grid(grid2, 0, col).strip().lower() for col in range(num_cols2)]
           
            # Check if headers match exactly
            if headers1 == headers2:
                print(f"    ✓ Column headers match exactly - merging tables")
                return True
           
            # Check similarity (allow minor differences)
            similarity_count = sum(1 for h1, h2 in zip(headers1, headers2) if h1 == h2)
            similarity_ratio = similarity_count / num_cols1
           
            if similarity_ratio >= 0.8:  # 80% match threshold
                print(f"    ✓ Column headers {similarity_ratio*100:.0f}% similar - merging tables")
                return True
            else:
                print(f"    ✗ Column headers only {similarity_ratio*100:.0f}% similar - not merging")
       
        return False
       
    except Exception as e:
        print(f"    Error in should_merge_tables_strict: {str(e)}")
        return False
 
 
def merge_table_group(doc: DoclingDocument, merge_group: list) -> None:
    """
    Merge a group of tables into the first table in the group.
   
    Args:
        doc: DoclingDocument object
        merge_group: List of table info dictionaries to merge
    """    
    try:
        # Get the first table (this will be the merged result)
        first_table = merge_group[0]['element']
        first_data = merge_group[0]['data']
       
        # Get grid from first table
        grid1 = first_data.grid
        num_cols = len(grid1[0]) if grid1 else 0
       
        # Collect all rows from all tables
        all_rows = []
       
        # Add rows from first table
        for row_idx in range(len(grid1)):
            row_texts = [get_cell_text_from_grid(grid1, row_idx, col_idx) for col_idx in range(num_cols)]
            all_rows.append(row_texts)
       
        # Add rows from subsequent tables
        for i in range(1, len(merge_group)):
            table_info = merge_group[i]
            table_data = table_info['data']
            grid_current = table_data.grid
           
            if not grid_current:
                continue
           
            # Check if first row is a header repetition
            skip_first_row = False
            if len(grid_current) > 0 and len(all_rows) > 0:
                first_row_current = [get_cell_text_from_grid(grid_current, 0, col_idx) for col_idx in range(num_cols)]
                first_row_merged = all_rows[0]
               
                # If first rows match (header repetition), skip the first row
                similarity_count = sum(
                    1 for h1, h2 in zip(first_row_merged, first_row_current)
                    if str(h1).strip().lower() == str(h2).strip().lower()
                )
               
                if similarity_count >= num_cols * 0.8:
                    skip_first_row = True
                    print(f"    Skipping repeated header row from page {table_info['page']}")
           
            # Add rows from current table
            start_row = 1 if skip_first_row else 0
            for row_idx in range(start_row, len(grid_current)):
                row_texts = [get_cell_text_from_grid(grid_current, row_idx, col_idx) for col_idx in range(num_cols)]
                all_rows.append(row_texts)
       
        # Update the table_cells list directly
        num_rows = len(all_rows)
       
        # Clear existing cells
        first_data.table_cells.clear()
       
        # Add new cells with merged content
        for row_idx, row in enumerate(all_rows):
            for col_idx, cell_text in enumerate(row):
                cell = TableCell(
                    text=cell_text,
                    row_span=1,
                    col_span=1,
                    start_row_offset_idx=row_idx,
                    end_row_offset_idx=row_idx+1,
                    start_col_offset_idx=col_idx,
                    end_col_offset_idx=col_idx+1,
                    column_header=(row_idx == 0),  # First row as headers
                    row_header=False
                )
                first_data.table_cells.append(cell)
       
        # Update num_rows and num_cols
        object.__setattr__(first_data, 'num_rows', num_rows)
        object.__setattr__(first_data, 'num_cols', num_cols)
       
        # # Force grid cache invalidation if it exists
        # if hasattr(first_data, '_grid_cache'):
        #     object.__setattr__(first_data, '_grid_cache', None)
       
        print(f"\n  ✓ Merged {len(merge_group)} tables: pages {[t['page'] for t in merge_group]}")
        print(f"    Final table: {num_rows} rows × {num_cols} columns")
       
    except Exception as e:
        print(f"  ✗ Error merging table group: {str(e)}")
        import traceback
        traceback.print_exc()
 
 
# # Apply the table merging
 
# merge_split_tables(doc_backup)
 
# # Export the processed document
# with open("data_3.txt", 'w', encoding="utf-8") as f:
#     f.write(doc_backup.export_to_markdown())