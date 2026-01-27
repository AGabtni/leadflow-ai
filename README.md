```

\# Company Extractor



Extract company names and URLs from Excel files.



\## Installation



1\. Install Python 3.7 or higher

2\. Install dependencies:

```bash

pip install -r requirements.txt

```



\## Usage

```bash

python extract\_companies.py <path\_to\_excel\_file>

```



The script will automatically detect columns containing company names and URLs/websites.



\## Output Format

```

Company 1: \[Name] - \[Website]

Company 2: \[Name] - \[Website]

...

Company 50: \[Name] - \[Website]

```



\## Requirements



\- Excel file must contain columns with "name" in the header (for company names)

\- Excel file must contain columns with "url", "website", or "link" in the header (for company URLs)

