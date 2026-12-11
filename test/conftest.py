import json
import pytest
import shutil
from pathlib import Path

from cets_empiar.settings import get_settings

@pytest.fixture
def input_data_dir():
    """Return path to input data directory"""
    return Path(__file__).parent / "input_data"


@pytest.fixture
def output_data_dir():
    """Return path to output data directory"""
    return Path(__file__).parent / "output_data"


@pytest.fixture(autouse=True)
def cleanup_test_cache():
    """Clean up cached mdoc files before each test"""
    
    cache_dir = get_settings().default_cache_dir
    test_entry_cache = cache_dir / "EMPIAR-99999"

    if test_entry_cache.exists():
        shutil.rmtree(test_entry_cache)
    
    yield 
    

@pytest.fixture
def write_empiar_crate(tmp_path):
    """Write the parts of a minimal RO-Crate that the converter reads."""

    def write(paths, accession_id="EMPIAR-99999"):
        columns = {"file_path": "http://bia/filePath", "dataset": "http://schema.org/isPartOf"}
        graph = [
            {"@id": "./", "@type": ["Dataset", "bia:Study"], "accessionId": accession_id},
            {"@id": "file_list.tsv", "@type": ["File", "bia:FileList"], "tableSchema": {"@id": "_:ts0"}},
            {"@id": "_:ts0", "@type": ["csvw:Schema"], "column": [{"@id": f"_:{name}"} for name in columns]},
        ]
        graph += [
            {"@id": f"_:{name}", "@type": ["csvw:Column"], "columnName": name, "propertyUrl": url}
            for name, url in columns.items()
        ]
        directory = tmp_path / "minimal"
        directory.mkdir(exist_ok=True)
        (directory / "ro-crate-metadata.json").write_text(json.dumps({"@graph": graph}))
        rows = ["file_path\tdataset"] + [f"{path}\t#d0" for path in paths]
        (directory / "file_list.tsv").write_text("\n".join(rows) + "\n")
        return directory

    return write
