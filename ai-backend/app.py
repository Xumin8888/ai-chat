from flask import Flask, request, jsonify, Response, stream_with_context, send_from_directory
from openai import OpenAI
from dotenv import load_dotenv
import os, shutil
from PyPDF2 import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
import dashscope
from dashscope import TextEmbedding
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import logging
from datetime import datetime

# 新增：配置日志
if not os.path.exists("logs"):
    os.mkdir("logs")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(message)s",
    handlers=[
       logging.FileHandler(f"logs/chat_{datetime.now().strftime('%Y%m%d')}.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

load_dotenv()
app = Flask(__name__)

# 初始化限流器
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["200 per day", "50 per hour"]
)

# 跨域配置
@app.after_request
def add_cors_headers(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET,POST,OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    return response

@app.route('/<path:path>', methods=["OPTIONS"])
def opt(path):
    return "",200

MODEL_MAP = {
    "doubao":{
        "key":os.getenv("DOUBAO_KEY"),
        "url":"https://ark.cn-beijing.volces.com/api/v3",
        "model":"ep-m-20260602173054-jmbn2"
    },
    "zhipu":{
        "key":os.getenv("ZHIPU_KEY"),
        "url":"https://open.bigmodel.cn/api/paas/v4/",
        "model":"glm-4-flash"
    },
    "qwen":{
        "key":os.getenv("QWEN_KEY"),
        "url":"https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model":"qwen-turbo"
    }
}

FAISS_PATH = "./faiss_db"
Q_KEY = os.getenv("QWEN_KEY")
dashscope.api_key = Q_KEY

class QwenEmbedding:
    def __call__(self, text):
        if isinstance(text, str):
            return self.embed_query(text)
        return self.embed_documents(text)

    def embed_documents(self, texts):
        res = TextEmbedding.call(model="text-embedding-v1", input=texts)
        return [i["embedding"] for i in res.output["embeddings"]]

    def embed_query(self, text):
        res = TextEmbedding.call(model="text-embedding-v1", input=[text])
        return res.output["embeddings"][0]["embedding"]

def get_embedding():
    return QwenEmbedding()

all_pdf_text = ""
text_splitter = RecursiveCharacterTextSplitter(chunk_size=1200, chunk_overlap=150)

# 上传安全配置
ALLOWED_EXTENSIONS = {"pdf"}
MAX_FILE_SIZE = 10 * 1024 * 1024

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.post("/api/upload_pdf")
@limiter.limit("10/minute")
def upload():
    try:
        global all_pdf_text
        file_list = request.files.getlist("pdf")
        if not file_list or len(file_list) == 0:
            return jsonify({"code":400,"msg":"未上传文件"}),400

        total_text = ""
        for f in file_list:
            fn = f.filename
            if not allowed_file(fn):
                return jsonify({"code":400,"msg":f"文件 {fn} 格式不支持，仅允许PDF"}),400

            f.seek(0, os.SEEK_END)
            file_size = f.tell()
            f.seek(0)
            if file_size > MAX_FILE_SIZE:
                return jsonify({"code":400,"msg":f"文件 {fn} 超过10MB限制"}),400

            f.save(fn)
            rd = PdfReader(fn)
            pt = ""
            for p in rd.pages:
                t = p.extract_text()
                if t:
                    pt += t
            total_text += pt
            os.remove(fn)

        short = "\n".join(text_splitter.split_text(total_text)[:6])
        all_pdf_text += short
        sp = text_splitter.split_text(total_text)
        emb = get_embedding()
        if os.path.exists(FAISS_PATH):
            db = FAISS.load_local(FAISS_PATH, emb, allow_dangerous_deserialization=True)
            db.add_texts(sp)
        else:
            db = FAISS.from_texts(sp, emb)
        db.save_local(FAISS_PATH)
        logger.info(f"上传成功：{len(file_list)}个PDF")
        return jsonify({"code":200,"msg":f"成功上传{len(file_list)}个PDF"})
    except Exception as e:
        logger.error(f"上传报错：{e}")
        return jsonify({"code":500,"msg":str(e)}),500

@app.post("/api/clear_kb")
def clear():
    global all_pdf_text
    all_pdf_text = ""
    if os.path.exists(FAISS_PATH):
        shutil.rmtree(FAISS_PATH)
    logger.info("知识库已清空")
    return jsonify({"code":200,"msg":"已清空"})

def stream_generate(model_type,prompt,user_msg):
    cfg = MODEL_MAP[model_type]
    cli = OpenAI(api_key=cfg["key"],base_url=cfg["url"])
    s = cli.chat.completions.create(model=cfg["model"],messages=[{"role":"user","content":prompt}],stream=True)
    
    # 新增：收集完整回复，用于日志
    full_response = ""
    for chunk in s:
        if chunk.choices and chunk.choices[0].delta.content:
            full_response += chunk.choices[0].delta.content
            yield chunk.choices[0].delta.content
    
    # 新增：记录日志
    logger.info(f"【模型】{model_type} | 【提问】{user_msg} | 【回复】{full_response}")

@app.post("/api/chat_stream")
@limiter.limit("20/minute")
def chat_stream():
    d = request.get_json()
    if not d or "model" not in d or "msg" not in d:
        return jsonify({"code":400,"msg":"参数错误"}),400
    return Response(stream_generate(d["model"],d["msg"],d["msg"]),mimetype="text/event-stream")

@app.post("/api/chat_pdf_stream")
@limiter.limit("20/minute")
def pdf_stream():
    try:
        data = request.get_json()
        if not data or "model" not in data or "msg" not in data:
            return jsonify({"code":400,"msg":"参数错误"}),400

        q = data["msg"]
        mode = data.get("search_type","full")
        global all_pdf_text
        if not all_pdf_text and not os.path.exists(FAISS_PATH):
            prompt = "未上传PDF"
        else:
            if mode == "full":
                doc = all_pdf_text[:3500]
                prompt = f"""依据文档回答：{doc}\n问题:{q}"""
            else:
                emb = get_embedding()
                db = FAISS.load_local(FAISS_PATH, emb, allow_dangerous_deserialization=True)
                hit = db.similarity_search(q,k=3)
                cnt = "\n".join([x.page_content for x in hit])
                prompt = f"""参考:{cnt}\n问题:{q}"""
        return Response(stream_generate(data["model"],prompt,q),mimetype="text/event-stream")
    except Exception as e:
        logger.error(f"FAISS检索报错：{e}")
        return jsonify({"code":500,"msg":str(e)}),500

# 托管前端静态页面，访问根路径直接打开页面
@app.route('/')
def index():
    return send_from_directory('static', 'index.html')

if __name__ == '__main__':
    # Docker/开源部署：关闭debug，保留0.0.0.0和多线程
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)