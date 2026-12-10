# Alterações locais dos submódulos

A branch `feat/augusto` do projeto 4SEC registra aqui as adaptações feitas sobre as revisões de origem. O clone com `git submodule update --init --recursive` obtém as revisões-base. Os dois diffs abaixo preservam as alterações completas para revisão e aplicação local.

## Imagens locais do DataScrapper

Em 10/12/2026, a maior pasta do projeto por tamanho total das imagens armazenadas diretamente nela era `DataScrapper/images_auto_annotate_labels/dataset-projeto`, com **4.099 imagens (653,3 MiB)**.

O diretório `DataScrapper/` reunia **4.706 imagens (751,3 MiB)** contando todas as subpastas visíveis, inclusive `dataset-projeto`. A medição considerou os arquivos de imagem presentes no disco, incluindo os ignorados pelo Git.

Após essa medição, Augusto moveu `dataset-projeto` para `/home/augusto/Dataset/dataset-projeto/`. O novo diretório contém **4.099 imagens, 4.098 arquivos de anotação e um `classes.txt`**. Duas imagens, uma JPG e outra WebP, compartilham o mesmo nome-base e o mesmo label. O caminho local fica em `DATASET_PROJETO_DIR` no `.env` da raiz. Para copiar esse conjunto por `rsync`, use a pasta externa como origem, pois a cópia da árvore do repositório já não a inclui.

## Como reaplicar em um clone novo

Na raiz do projeto, inicialize os submódulos com `git submodule update --init --recursive`. Na seção desejada, copie o conteúdo do bloco `diff` para um arquivo temporário, por exemplo `/tmp/4sec-submodulo.patch`. Entre no diretório do submódulo e confira com `git rev-parse HEAD` se ele está na revisão-base indicada. Execute dentro dele:

```bash
git apply --check /tmp/4sec-submodulo.patch && git apply /tmp/4sec-submodulo.patch
git status --short
```

## DataScrapper/google-images-download

O `DataScrapper/execute.sh` usa as opções de saída em pasta única e chama os dois coletores. Em um clone novo, aplique este diff antes de executar essa coleta.

- `bing_scraper.py` passa a buscar em português do Brasil, preserva parâmetros nas URLs de imagem, reconhece AVIF e descarta respostas cujo tipo declarado não é de imagem. A opção `--flat_directory` grava na pasta de saída e `--anonimo` inicia o Chrome em modo anônimo.
- `google_scraper.py` adiciona coleta de URLs do Google Imagens via Selenium. Permite imprimir os endereços ou baixar imagens com prefixo, limite e diretório de destino. Ao identificar uma página de bloqueio durante a busca, encerra a coleta.

Revisão-base `dd4c1d44d55200eedbc7c0b0766b229f01431107`  
Commit local documentado `0c158cf207369e34a0d92ce8e28baf5df8a020bb`

<details>
<summary>Ver diff completo</summary>

```diff
diff --git a/bing_scraper.py b/bing_scraper.py
index 69d6ee6..c973da7 100644
--- a/bing_scraper.py
+++ b/bing_scraper.py
@@ -20,13 +20,39 @@ import sys
 import time  # Importing the time library to check the time of code execution
 import urllib.request
 from http.client import BadStatusLine, IncompleteRead
-from urllib.parse import quote
+from urllib.parse import quote, urlsplit, urlunsplit
 from urllib.request import HTTPError, Request, URLError, urlopen
 
 from tqdm import tqdm
 
 http.client._MAXHEADERS = 1000
 
+IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".gif", ".png", ".bmp", ".svg", ".webp", ".ico", ".avif"]
+CONTENT_TYPE_EXTENSIONS = {
+    "image/jpeg": "jpg",
+    "image/gif": "gif",
+    "image/png": "png",
+    "image/bmp": "bmp",
+    "image/svg+xml": "svg",
+    "image/webp": "webp",
+    "image/x-icon": "ico",
+    "image/vnd.microsoft.icon": "ico",
+    "image/avif": "avif",
+}
+
+
+def normalize_download_url(url):
+    parts = urlsplit(html.unescape(url))
+    path = quote(parts.path, safe="/%:@")
+    query = quote(parts.query, safe="=&?/:;+,%@")
+    return urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))
+
+
+def image_format_from_url(url):
+    path = urlsplit(html.unescape(url)).path.lower()
+    match = re.search(r"\.(jpg|jpeg|gif|png|bmp|svg|webp|ico|avif)(?:$|[^a-z0-9])", path)
+    return match.group(1) if match else ""
+
 args_list = [
     "keywords",
     "keywords_from_file",
@@ -60,6 +86,7 @@ args_list = [
     "language",
     "prefix",
     "chromedriver",
+    "anonimo",
     "related_images",
     "safe_search",
     "no_numbering",
@@ -114,7 +141,7 @@ def user_input():
             help="download images with specific format",
             type=str,
             required=False,
-            choices=["jpg", "gif", "png", "bmp", "svg", "webp", "ico"],
+            choices=["jpg", "gif", "png", "bmp", "svg", "webp", "ico", "avif"],
         )
         parser.add_argument("-u", "--url", help="search with google image URL", type=str, required=False)
         parser.add_argument(
@@ -126,6 +153,12 @@ def user_input():
         parser.add_argument(
             "-i", "--image_directory", help="download images in a specific sub-directory", type=str, required=False
         )
+        parser.add_argument(
+            "--flat_directory",
+            default=False,
+            help="download images directly in the output directory, without a search-term sub-directory",
+            action="store_true",
+        )
         parser.add_argument(
             "-d", "--delay", help="delay in seconds to wait between downloading two images", type=int, required=False
         )
@@ -319,6 +352,7 @@ def user_input():
         )
         parser.add_argument("-px", "--proxy", help="specify a proxy address and port", type=str, required=False)
         parser.add_argument("-cd", "--chromedriver", help="chromedriver path", type=str)
+        parser.add_argument("--anonimo", default=False, help="Run ChromeDriver in incognito mode", action="store_true")
         parser.add_argument(
             "-ri",
             "--related_images",
@@ -373,8 +407,15 @@ def user_input():
         # args.chromedriver = './chromedriver'
 
         if args.search:  # construct url
-            args.url = f'https://www.bing.com/images/search?q={args.search.replace(" ", "%20")}'
-            args.image_directory = args.search.replace(" ", "_")
+            args.url = (
+                "https://www.bing.com/images/search"
+                f"?q={quote(args.search.encode('utf-8'))}"
+                "&mkt=pt-BR&setlang=pt-BR&cc=BR"
+            )
+            if args.flat_directory:
+                args.image_directory = ""
+            else:
+                args.image_directory = args.search.replace(" ", "_")
 
         arguments = vars(args)
         records.append(arguments)
@@ -404,18 +445,30 @@ class googleimagesdownload:
             sys.exit()
 
     # Download Page for more than 100 images
-    def download_extended_page(self, url, chromedriver):
+    def download_extended_page(self, url, chromedriver, anonimo=False):
         """Downloads an extended webpage content using Selenium, given a URL and Chromedriver path."""
         from selenium import webdriver
         from selenium.webdriver.chrome.service import Service
         from selenium.webdriver.common.by import By
         from selenium.webdriver.common.keys import Keys
+        from selenium.common.exceptions import TimeoutException
 
         service = Service(chromedriver)
         options = webdriver.ChromeOptions()
 
         options.add_argument("--no-sandbox")
-        options.add_argument("--headless")
+        options.add_argument("--headless=new")
+        options.add_argument("--disable-dev-shm-usage")
+        options.add_argument("--disable-blink-features=AutomationControlled")
+        options.add_argument(
+            "--user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
+            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
+        )
+        options.add_experimental_option("excludeSwitches", ["enable-automation"])
+        options.add_experimental_option("useAutomationExtension", False)
+        if anonimo:
+            options.add_argument("--incognito")
+        options.page_load_strategy = "eager"
 
         try:
             browser = webdriver.Chrome(service=service, options=options)
@@ -426,9 +479,13 @@ class googleimagesdownload:
             )
             sys.exit()
         browser.set_window_size(1920, 3840)  # 4k
+        browser.set_page_load_timeout(45)
 
         # Open the link
-        browser.get(url)
+        try:
+            browser.get(url)
+        except TimeoutException:
+            print("⚠️  Timeout ao carregar a pagina. Continuando com o HTML carregado parcialmente...")
         time.sleep(0.5)
 
         element = browser.find_element(By.TAG_NAME, "body")
@@ -444,7 +501,7 @@ class googleimagesdownload:
             time.sleep(random.random() * 0.2 + 0.1)  # bot id protection
 
         source = browser.page_source  # page source
-        browser.close()  # close browser
+        browser.quit()  # close browser
 
         return source
 
@@ -507,14 +564,13 @@ class googleimagesdownload:
         """Formats input object by cleaning and structuring image-related fields, returning a dictionary with formatted
         image data.
         """
-        if "?" in object["murl"]:
-            object["murl"] = object["murl"].split("?")[0]
+        object["murl"] = html.unescape(object["murl"])
         formatted_object = {
-            "image_format": object["murl"].split(".")[-1],
+            "image_format": image_format_from_url(object["murl"]),
             "image_height": False,
             "image_width": False,
         }
-        formatted_object["image_link"] = object["murl"].replace(" ", "+")
+        formatted_object["image_link"] = object["murl"]
         formatted_object["image_description"] = object["desc"]
         formatted_object["image_host"] = object["purl"]
         formatted_object["image_source"] = object["purl"]
@@ -723,6 +779,7 @@ class googleimagesdownload:
                     "svg": "ift:svg",
                     "webp": "webp",
                     "ico": "ift:ico",
+                    "avif": "ift:avif",
                     "raw": "ift:craw",
                 },
             ],
@@ -810,6 +867,8 @@ class googleimagesdownload:
             if not os.path.exists(main_directory):
                 os.makedirs(main_directory)
                 time.sleep(0.2)
+            if not dir_name:
+                return
             path = dir_name
             sub_directory = os.path.join(main_directory, path)
             if not os.path.exists(sub_directory):
@@ -851,22 +910,38 @@ class googleimagesdownload:
             return "fail", "Image ignored due to 'ignore url' parameter", None, image_url
 
         try:
+            request_url = normalize_download_url(image_url)
             req = Request(
-                image_url,
+                request_url,
                 headers={
-                    "User-Agent": "Mozilla/5.0 (X11; Linux i686) AppleWebKit/537.17 (KHTML, like Gecko) Chrome/24.0.1312.27 Safari/537.17"
+                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
+                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
+                    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
+                    "Referer": "https://www.bing.com/",
                 },
             )
             try:
                 # timeout time to download an image
                 timeout = float(socket_timeout) if socket_timeout else 10
                 response = urlopen(req, None, timeout)
+                content_type = response.headers.get("Content-Type", "")
                 data = response.read()
                 response.close()
 
-                extensions = [".jpg", ".jpeg", ".gif", ".png", ".bmp", ".svg", ".webp", ".ico"]
+                if content_type and not content_type.lower().startswith("image/"):
+                    download_status = "fail"
+                    download_message = f"Non-image content type returned ({content_type}). Skipping..."
+                    return_image_name = ""
+                    absolute_path = ""
+                    download_message = f"{image_url} {download_message}"
+                    return download_status, download_message, return_image_name, absolute_path
+
+                image_format = image_format or CONTENT_TYPE_EXTENSIONS.get(content_type.split(";")[0].strip().lower(), "")
+                extensions = IMAGE_EXTENSIONS
                 # keep everything after the last '/'
-                image_name = str(image_url[(image_url.rfind("/")) + 1 :])
+                image_name = str(urlsplit(image_url).path[(urlsplit(image_url).path.rfind("/")) + 1 :])
+                if not image_name:
+                    image_name = f"image.{image_format}" if image_format else "image"
                 if format and (not image_format or image_format != format):
                     download_status = "fail"
                     download_message = "Wrong image format returned. Skipping..."
@@ -890,9 +965,10 @@ class googleimagesdownload:
                 # prefix name in image
                 prefix = f"{prefix} " if prefix else ""
                 if no_numbering:
-                    path = f"{main_directory}/{dir_name}/{prefix}{image_name}"
+                    output_name = f"{prefix}{image_name}"
                 else:
-                    path = f"{main_directory}/{dir_name}/{prefix}{str(count)}.{image_name}"
+                    output_name = f"{prefix}{str(count)}.{image_name}"
+                path = os.path.join(main_directory, dir_name, output_name) if dir_name else os.path.join(main_directory, output_name)
 
                 try:
                     with open(path, "wb") as output_file:
@@ -1182,7 +1258,9 @@ class googleimagesdownload:
                     #     print("Downloading images for: " + (pky) + (search_keyword[i]) + (sky) + " ...")
                     search_term = pky + search_keyword[i] + sky
 
-                    if arguments["image_directory"]:
+                    if arguments.get("flat_directory"):
+                        dir_name = ""
+                    elif arguments["image_directory"]:
                         dir_name = arguments["image_directory"]
                     else:
                         dir_name = search_term + (
@@ -1207,7 +1285,7 @@ class googleimagesdownload:
                     if limit < 1:  # if limit < 101
                         raw_html = self.download_page(url)  # download page
                     else:
-                        raw_html = self.download_extended_page(url, arguments["chromedriver"])
+                        raw_html = self.download_extended_page(url, arguments["chromedriver"], arguments.get("anonimo", False))
 
                     if not arguments["silent_mode"] and arguments["download"]:
                         print("Downloading images...")
@@ -1237,7 +1315,9 @@ class googleimagesdownload:
                             if limit < 1:  # if limit < 101:
                                 new_raw_html = self.download_page(value)  # download page
                             else:
-                                new_raw_html = self.download_extended_page(value, arguments["chromedriver"])
+                                new_raw_html = self.download_extended_page(
+                                    value, arguments["chromedriver"], arguments.get("anonimo", False)
+                                )
                             self.create_directories(main_directory, final_search_term)
                             self._get_all_items(
                                 new_raw_html, main_directory, search_term + " - " + key, limit, arguments
diff --git a/google_scraper.py b/google_scraper.py
new file mode 100644
index 0000000..278c9ab
--- /dev/null
+++ b/google_scraper.py
@@ -0,0 +1,241 @@
+from __future__ import annotations
+
+import argparse
+import html
+import re
+import sys
+import time
+import urllib.request
+from pathlib import Path
+from urllib.parse import quote, quote_plus, urlparse, urlsplit, urlunsplit
+
+from selenium import webdriver
+from selenium.webdriver.chrome.service import Service
+from selenium.webdriver.common.by import By
+from selenium.webdriver.common.keys import Keys
+
+
+IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".gif", ".png", ".bmp", ".svg", ".webp", ".ico", ".avif"}
+GOOGLE_BLOCK_PATTERNS = ("recaptcha", "unusual traffic", "/sorry/", "detected unusual traffic")
+CONTENT_TYPE_EXTENSIONS = {
+    "image/jpeg": ".jpg",
+    "image/gif": ".gif",
+    "image/png": ".png",
+    "image/bmp": ".bmp",
+    "image/svg+xml": ".svg",
+    "image/webp": ".webp",
+    "image/x-icon": ".ico",
+    "image/vnd.microsoft.icon": ".ico",
+    "image/avif": ".avif",
+}
+
+
+def is_candidate_image_url(url: str) -> bool:
+    if url.startswith("data:image/"):
+        return True
+    parsed = urlparse(url)
+    if parsed.scheme not in ("http", "https"):
+        return False
+    suffix = Path(parsed.path).suffix.lower()
+    return suffix in IMAGE_EXTENSIONS or not suffix
+
+
+def normalize_download_url(url: str) -> str:
+    parts = urlsplit(html.unescape(url))
+    path = quote(parts.path, safe="/%:@")
+    query = quote(parts.query, safe="=&?/:;+,%@")
+    return urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))
+
+
+def is_google_blocked(page_source: str, current_url: str) -> bool:
+    haystack = f"{current_url}\n{page_source}".lower()
+    return any(pattern in haystack for pattern in GOOGLE_BLOCK_PATTERNS)
+
+
+def parse_args() -> argparse.Namespace:
+    parser = argparse.ArgumentParser(description="Download images from Google Images.")
+    parser.add_argument("--search", type=str, required=True, help="Search term.")
+    parser.add_argument("-l", "--limit", type=int, default=10, help="Maximum images to download.")
+    parser.add_argument("-f", "--format", choices=["jpg", "gif", "png", "bmp", "svg", "webp", "ico", "avif"])
+    parser.add_argument("-o", "--output_directory", type=str, default="images", help="Main output directory.")
+    parser.add_argument("-i", "--image_directory", type=str, required=False, help="Optional sub-directory.")
+    parser.add_argument("--flat_directory", action="store_true", help="Save directly in the output directory.")
+    parser.add_argument("-pr", "--prefix", default=False, type=str, help="Prefix for image names.")
+    parser.add_argument("-cd", "--chromedriver", type=str, required=True, help="Chromedriver path.")
+    parser.add_argument("--anonimo", action="store_true", help="Run ChromeDriver in incognito mode.")
+    parser.add_argument("--socket_timeout", type=int, default=10, help="Download timeout in seconds.")
+    parser.add_argument("--download", action="store_true", help="Download images instead of only printing URLs.")
+    parser.add_argument("-p", "--print_urls", action="store_true", help="Print collected image URLs.")
+    return parser.parse_args()
+
+
+def build_browser(chromedriver: str, anonimo: bool = False) -> webdriver.Chrome:
+    options = webdriver.ChromeOptions()
+    options.add_argument("--no-sandbox")
+    options.add_argument("--headless=new")
+    options.add_argument("--disable-dev-shm-usage")
+    options.add_argument("--disable-blink-features=AutomationControlled")
+    options.add_argument(
+        "--user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
+        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
+    )
+    options.add_experimental_option("excludeSwitches", ["enable-automation"])
+    options.add_experimental_option("useAutomationExtension", False)
+    if anonimo:
+        options.add_argument("--incognito")
+    options.page_load_strategy = "eager"
+    service = Service(chromedriver)
+    browser = webdriver.Chrome(service=service, options=options)
+    browser.set_page_load_timeout(45)
+    return browser
+
+
+def add_url(urls: list[str], seen: set[str], url: str | None) -> bool:
+    if not url or not url.startswith("http") or url in seen:
+        return False
+    if not is_candidate_image_url(url):
+        return False
+    seen.add(url)
+    urls.append(html.unescape(url))
+    return True
+
+
+def extract_urls_from_html(page_source: str, urls: list[str], seen: set[str], limit: int) -> None:
+    decoded = html.unescape(page_source).replace("\\u003d", "=").replace("\\u0026", "&")
+    for match in re.findall(r"https?://[^\"'<>\\]+", decoded):
+        if "google.com" in match and "imgres" not in match:
+            continue
+        if "gstatic.com" not in match and not any(ext in match.lower() for ext in IMAGE_EXTENSIONS) and "/api/" not in match:
+            continue
+        add_url(urls, seen, match)
+        if len(urls) >= limit:
+            return
+
+
+def collect_image_urls(search: str, limit: int, chromedriver: str, anonimo: bool = False) -> list[str]:
+    browser = build_browser(chromedriver, anonimo)
+    try:
+        url = f"https://www.google.com/search?udm=2&tbm=isch&hl=pt-BR&gl=br&q={quote_plus(search)}"
+        print(f"Searching for {url}")
+        browser.set_window_size(1920, 3840)
+        try:
+            browser.get(url)
+        except Exception:
+            print("⚠️  Timeout ao carregar o Google. Continuando com o HTML carregado parcialmente...")
+        time.sleep(1)
+        if is_google_blocked(browser.page_source, browser.current_url):
+            print("Google bloqueou a busca com reCAPTCHA/unusual traffic. Nenhuma imagem sera baixada.")
+            return []
+
+        body = browser.find_element(By.TAG_NAME, "body")
+        urls: list[str] = []
+        seen: set[str] = set()
+
+        for _ in range(30):
+            image_urls = browser.execute_script(
+                """
+                return Array.from(document.images)
+                  .map((img) => img.currentSrc || img.src || img.dataset.src || "")
+                  .filter(Boolean);
+                """
+            )
+            for src in image_urls:
+                add_url(urls, seen, src)
+                if len(urls) >= limit:
+                    return urls
+
+            extract_urls_from_html(browser.page_source, urls, seen, limit)
+            if len(urls) >= limit:
+                return urls
+            if is_google_blocked(browser.page_source, browser.current_url):
+                print("Google bloqueou a busca com reCAPTCHA/unusual traffic. Nenhuma imagem sera baixada.")
+                return []
+
+            body.send_keys(Keys.PAGE_DOWN)
+            time.sleep(0.2)
+
+        print(f"Google image URLs collected: {len(urls)}")
+        return urls
+    finally:
+        browser.quit()
+
+
+def infer_extension(url: str, content_type: str | None, requested_format: str | None) -> str | None:
+    if requested_format:
+        return f".{requested_format}"
+
+    path_suffix = Path(urlparse(url).path).suffix.lower()
+    if path_suffix in IMAGE_EXTENSIONS:
+        return path_suffix
+
+    if content_type:
+        return CONTENT_TYPE_EXTENSIONS.get(content_type.split(";")[0].strip().lower())
+
+    return ".jpg"
+
+
+def download_image(url: str, destination: Path, timeout: int, requested_format: str | None) -> bool:
+    request = urllib.request.Request(
+        normalize_download_url(url),
+        headers={
+            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
+            "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
+            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
+            "Referer": "https://www.google.com/",
+        },
+    )
+
+    try:
+        with urllib.request.urlopen(request, timeout=timeout) as response:
+            content_type = response.headers.get("Content-Type")
+            if content_type and not content_type.lower().startswith("image/"):
+                return False
+            extension = infer_extension(url, content_type, requested_format)
+            if not extension:
+                return False
+
+            if requested_format and extension != f".{requested_format}":
+                return False
+
+            destination = destination.with_suffix(extension)
+            destination.write_bytes(response.read())
+            print(f"completed ====> {destination.name}")
+            return True
+    except Exception as exc:
+        print(f"Image download failed: {url} Error: {exc}")
+        return False
+
+
+def main() -> None:
+    args = parse_args()
+    output_dir = Path(args.output_directory)
+    if args.flat_directory:
+        target_dir = output_dir
+    else:
+        target_dir = output_dir / (args.image_directory or args.search.replace(" ", "_"))
+    target_dir.mkdir(parents=True, exist_ok=True)
+
+    urls = collect_image_urls(args.search, args.limit, args.chromedriver, args.anonimo)
+    if args.print_urls:
+        for url in urls:
+            print(url)
+
+    if not args.download:
+        return
+
+    prefix = f"{args.prefix} " if args.prefix else ""
+    downloaded = 0
+    for index, url in enumerate(urls, start=1):
+        destination = target_dir / f"{prefix}{index}.google"
+        if download_image(url, destination, args.socket_timeout, args.format):
+            downloaded += 1
+        if downloaded >= args.limit:
+            break
+
+    print(f"Google images downloaded: {downloaded}/{args.limit}")
+    if downloaded == 0 and args.limit > 0:
+        sys.exit(1)
+
+
+if __name__ == "__main__":
+    main()
```

</details>

## PreAnotacao

- `Dockerfile` separa a compilação da execução em dois estágios com Node 20. O primeiro compila o cliente com Vite e o servidor com esbuild. O segundo instala as dependências de produção pelo `yarn.lock` e copia `dist`.
- `.dockerignore` exclui do contexto de build os metadados do Git, dependências locais, artefatos compilados, logs de pacote e arquivos de configuração Docker.
- `server/runtime.ts` reúne o log e a entrega dos arquivos estáticos, incluindo o retorno de `index.html` para as rotas do cliente. `server/index.ts` importa esse módulo na inicialização e carrega `server/vite.ts` apenas em desenvolvimento. O Vite e sua configuração são carregados dentro de `setupVite`.

Revisão-base `d2e8b2812a729dc7da2904256e6de77494862600`  
Commit local documentado `44fecee3c97cdc3341943d3aba299b20b9079033`

<details>
<summary>Ver diff completo</summary>

```diff
diff --git a/.dockerignore b/.dockerignore
new file mode 100644
index 0000000..2786b46
--- /dev/null
+++ b/.dockerignore
@@ -0,0 +1,7 @@
+.git
+node_modules
+dist
+npm-debug.log*
+yarn-error.log*
+Dockerfile*
+docker-compose.yaml
diff --git a/Dockerfile b/Dockerfile
index d85b477..1aa53fd 100644
--- a/Dockerfile
+++ b/Dockerfile
@@ -1,15 +1,34 @@
-# build environment
-FROM node:20-slim
+FROM node:20-slim AS build
 
 WORKDIR /app
 
-COPY package.json ./
+COPY package.json yarn.lock ./
 
-RUN yarn
+RUN yarn --frozen-lockfile
 
 COPY . ./
 
-RUN yarn build
+RUN yarn vite build \
+    && yarn esbuild server/index.ts \
+        --platform=node \
+        --packages=external \
+        --external:./vite \
+        --bundle \
+        --format=esm \
+        --outdir=dist
+
+
+FROM node:20-slim AS runtime
+
+ENV NODE_ENV=production
+
+WORKDIR /app
+
+COPY package.json yarn.lock ./
+RUN yarn install --frozen-lockfile --production \
+    && yarn cache clean
+
+COPY --from=build /app/dist ./dist
 
 EXPOSE 3000
 
diff --git a/server/index.ts b/server/index.ts
index b5fd0d6..1af2800 100644
--- a/server/index.ts
+++ b/server/index.ts
@@ -1,6 +1,6 @@
 import express, { type Request, Response, NextFunction } from "express";
 import { registerRoutes } from "./routes";
-import { setupVite, serveStatic, log } from "./vite";
+import { serveStatic, log } from "./runtime";
 
 const app = express();
 app.use(express.json());
@@ -51,6 +51,7 @@ app.use((req, res, next) => {
   // setting up all the other routes so the catch-all route
   // doesn't interfere with the other routes
   if (app.get("env") === "development") {
+    const { setupVite } = await import("./vite");
     await setupVite(app, server);
   } else {
     serveStatic(app);
diff --git a/server/runtime.ts b/server/runtime.ts
new file mode 100644
index 0000000..d46c640
--- /dev/null
+++ b/server/runtime.ts
@@ -0,0 +1,33 @@
+import express, { type Express } from "express";
+import fs from "fs";
+import path, { dirname } from "path";
+import { fileURLToPath } from "url";
+
+const __filename = fileURLToPath(import.meta.url);
+const __dirname = dirname(__filename);
+
+export function log(message: string, source = "express") {
+  const formattedTime = new Date().toLocaleTimeString("en-US", {
+    hour: "numeric",
+    minute: "2-digit",
+    second: "2-digit",
+    hour12: true,
+  });
+
+  console.log(`${formattedTime} [${source}] ${message}`);
+}
+
+export function serveStatic(app: Express) {
+  const distPath = path.resolve(__dirname, "public");
+
+  if (!fs.existsSync(distPath)) {
+    throw new Error(
+      `Could not find the build directory: ${distPath}, make sure to build the client first`,
+    );
+  }
+
+  app.use(express.static(distPath));
+  app.use("*", (_req, res) => {
+    res.sendFile(path.resolve(distPath, "index.html"));
+  });
+}
diff --git a/server/vite.ts b/server/vite.ts
index f49e319..952006d 100644
--- a/server/vite.ts
+++ b/server/vite.ts
@@ -1,28 +1,19 @@
-import express, { type Express } from "express";
+import { type Express } from "express";
 import fs from "fs";
 import path, { dirname } from "path";
 import { fileURLToPath } from "url";
-import { createServer as createViteServer, createLogger } from "vite";
 const __filename = fileURLToPath(import.meta.url);
 const __dirname = dirname(__filename);
 import { type Server } from "http";
-import viteConfig from "../vite.config";
 import { nanoid } from "nanoid";
-
-const viteLogger = createLogger();
-
-export function log(message: string, source = "express") {
-  const formattedTime = new Date().toLocaleTimeString("en-US", {
-    hour: "numeric",
-    minute: "2-digit",
-    second: "2-digit",
-    hour12: true,
-  });
-
-  console.log(`${formattedTime} [${source}] ${message}`);
-}
+import { log } from "./runtime";
 
 export async function setupVite(app: Express, server: Server) {
+  // Dependências de build/desenvolvimento não são carregadas no runtime de
+  // produção, permitindo que a imagem final use apenas dependencies.
+  const { createServer: createViteServer, createLogger } = await import("vite");
+  const { default: viteConfig } = await import("../vite.config");
+  const viteLogger = createLogger();
   const vite = await createViteServer({
     ...viteConfig,
     configFile: false,
@@ -63,20 +54,3 @@ export async function setupVite(app: Express, server: Server) {
     }
   });
 }
-
-export function serveStatic(app: Express) {
-  const distPath = path.resolve(__dirname, "public");
-
-  if (!fs.existsSync(distPath)) {
-    throw new Error(
-      `Could not find the build directory: ${distPath}, make sure to build the client first`,
-    );
-  }
-
-  app.use(express.static(distPath));
-
-  // fall through to index.html if the file doesn't exist
-  app.use("*", (_req, res) => {
-    res.sendFile(path.resolve(distPath, "index.html"));
-  });
-}
```

</details>
