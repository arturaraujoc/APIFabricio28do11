import sys
import time
from loguru import logger
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
import pymysql

# =========================================================================
# CONFIGURAÇÃO DE LOGS (LOGURU)
# =========================================================================
logger.remove()
logger.add(
    sys.stdout,
    level="INFO",
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
)
logger.add(
    "logs/termoterapia_api.log",
    rotation="10 MB",
    retention="7 days",
    level="INFO",
)

# =========================================================================
# MÉTRICAS PROMETHEUS
# =========================================================================
HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total de requisições HTTP recebidas pela Termoterapia API",
    ["method", "endpoint", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "Duração das requisições HTTP em segundos",
    ["method", "endpoint"],
)

app = FastAPI(title="Termoterapia API", version="1.0")

# Configuração de CORS (Essencial para o front-end conversar com o backend)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)

    route = request.scope.get("route")
    endpoint = route.path if route else request.url.path
    method = request.method
    inicio = time.perf_counter()

    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception as exc:
        duracao = time.perf_counter() - inicio
        HTTP_REQUESTS_TOTAL.labels(method=method, endpoint=endpoint, status_code="500").inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(method=method, endpoint=endpoint).observe(duracao)
        logger.exception(f"Erro não tratado em {method} {endpoint} após {duracao:.4f}s: {exc}")
        raise

    duracao = time.perf_counter() - inicio
    HTTP_REQUESTS_TOTAL.labels(method=method, endpoint=endpoint, status_code=str(status_code)).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(method=method, endpoint=endpoint).observe(duracao)

    if status_code >= 500:
        logger.error(f"{method} {endpoint} -> {status_code} ({duracao:.4f}s)")
    elif status_code >= 400:
        logger.warning(f"{method} {endpoint} -> {status_code} ({duracao:.4f}s)")
    else:
        logger.info(f"{method} {endpoint} -> {status_code} ({duracao:.4f}s)")

    return response


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Configuração da conexão com o MySQL
def conectar_banco():
    return pymysql.connect(
        host="localhost",
        user="root",
        password="",
        database="termoterapia_db",
        cursorclass=pymysql.cursors.DictCursor,
    )


# Modelo de dados que a API espera receber do Front-end (Pydantic)
class UsuarioSchema(BaseModel):
    nome: str
    email: str
    senha: str
    role: str          # 'p' (paciente) ou 'f' (fisioterapeuta/estudante)
    subRole: str       # 'paciente', 'profissional' ou 'estudante'
    crefito: str = ""
    instituicao: str = ""


@app.get("/")
def home():
    return {"mensagem": "API de Termoterapia rodando com sucesso!"}


# Rota de Cadastro de Usuários (Salvando no MySQL)
@app.post("/api/register")
def registrar_usuario(usuario: UsuarioSchema):
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("SELECT id FROM usuarios WHERE email = %s", (usuario.email,))
            if cursor.fetchone():
                raise HTTPException(status_code=400, detail="Este e-mail já está cadastrado.")

            sql = """
                INSERT INTO usuarios (nome, email, senha, role, sub_role, crefito, instituicao, aprovado)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """
            aprovado = True if usuario.role == 'f' and usuario.subRole == 'profissional' else False

            cursor.execute(sql, (
                usuario.nome,
                usuario.email,
                usuario.senha,
                usuario.role,
                usuario.subRole,
                usuario.crefito,
                usuario.instituicao,
                aprovado,
            ))
            conexao.commit()
            logger.info(f"Novo usuário cadastrado: {usuario.email} ({usuario.subRole})")

            return {
                "ok": True,
                "mensagem": "Usuário cadastrado com sucesso no MySQL!",
                "usuario": {
                    "nome": usuario.nome,
                    "email": usuario.email,
                    "role": usuario.role,
                    "subRole": usuario.subRole,
                },
            }
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        logger.error(f"Falha ao cadastrar usuário {usuario.email}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conexao.close()


# Modelo para o Login
class LoginSchema(BaseModel):
    email: str
    senha: str


# Rota GET para listar todos os usuários cadastrados no MySQL
@app.get("/api/usuarios")
def listar_usuarios():
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("SELECT id, nome, email, role, sub_role, crefito, instituicao, aprovado FROM usuarios")
            usuarios = cursor.fetchall()
            return {"ok": True, "usuarios": usuarios}
    finally:
        conexao.close()


# Rota de Login (Verificando no MySQL)
@app.post("/api/login")
def fazer_login(dados: LoginSchema):
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            sql = "SELECT id, nome, email, role, sub_role, crefito, instituicao FROM usuarios WHERE email = %s AND senha = %s"
            cursor.execute(sql, (dados.email, dados.senha))
            usuario = cursor.fetchone()

            if not usuario:
                logger.warning(f"Tentativa de login inválida para: {dados.email}")
                raise HTTPException(status_code=401, detail="E-mail ou senha incorretos.")

            logger.info(f"Login realizado com sucesso: {dados.email}")
            return {
                "ok": True,
                "mensagem": "Login realizado com sucesso!",
                "usuario": usuario,
            }
    finally:
        conexao.close()


@app.get("/api/condicoes")
def listar_condicoes():
    connection = conectar_banco()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM condicoes")
            condicoes = cursor.fetchall()
            return {"ok": True, "condicoes": condicoes}
    finally:
        connection.close()


@app.get("/api/recursos")
def listar_recursos():
    connection = conectar_banco()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM recursos")
            recursos = cursor.fetchall()
            return {"ok": True, "recursos": recursos}
    finally:
        connection.close()


# =========================================================================
# MODELOS PYDANTIC PARA CADASTRO (POST)
# =========================================================================

class CondicaoCreateSchema(BaseModel):
    nome: str
    regiao: str
    objetivo: str
    resumo_evidencia: str = ""
    evidencia_insuficiente: str = ""
    observacao: str = ""


class RecursoCreateSchema(BaseModel):
    codigo_str: str
    nome: str
    categoria: str
    descricao: str = ""
    mecanismo: str = ""
    certeza: str = ""
    desfechos: str = ""
    parametros_estudos: str = ""
    contraindicacoes: str = ""
    eventos_adversos: str = ""
    referencias: str = ""
    ultima_revisao: str = ""
    cls: str = ""


# =========================================================================
# ROTAS POST PARA CONDIÇÕES E RECURSOS
# =========================================================================

@app.post("/api/condicoes")
def criar_condicao(dados: CondicaoCreateSchema):
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            sql = """
                INSERT INTO condicoes (nome, regiao, objetivo, resumo_evidencia, evidencia_insuficiente, observacao)
                VALUES (%s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (
                dados.nome,
                dados.regiao,
                dados.objetivo,
                dados.resumo_evidencia,
                dados.evidencia_insuficiente,
                dados.observacao,
            ))
            conexao.commit()
            novo_id = cursor.lastrowid
            return {
                "ok": True,
                "mensagem": "Condição clínica cadastrada com sucesso no MySQL!",
                "id": novo_id,
            }
    except Exception as e:
        logger.error(f"Erro ao cadastrar condição clínica: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conexao.close()


@app.post("/api/recursos")
def criar_recurso(dados: RecursoCreateSchema):
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            sql = """
                INSERT INTO recursos (codigo_str, nome, categoria, descricao, mecanismo, certeza, desfechos, parametros_estudos, contraindicacoes, eventos_adversos, referencias, ultima_revisao, cls)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (
                dados.codigo_str,
                dados.nome,
                dados.categoria,
                dados.descricao,
                dados.mecanismo,
                dados.certeza,
                dados.desfechos,
                dados.parametros_estudos,
                dados.contraindicacoes,
                dados.eventos_adversos,
                dados.referencias,
                dados.ultima_revisao,
                dados.cls,
            ))
            conexao.commit()
            novo_id = cursor.lastrowid
            return {
                "ok": True,
                "mensagem": "Recurso físico cadastrado com sucesso no MySQL!",
                "id": novo_id,
            }
    except Exception as e:
        logger.error(f"Erro ao cadastrar recurso físico: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conexao.close()


# Modelo para receber o registro de tratamento do paciente
class TratamentoSchema(BaseModel):
    usuario_email: str
    recurso: str
    regiao_local: str
    nivel_dor: int
    sintomas: list


@app.post("/api/tratamentos")
def salvar_tratamento(dados: TratamentoSchema):
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            sintomas_str = ", ".join(dados.sintomas) if dados.sintomas else "Nenhum"
            sql = """
                INSERT INTO tratamentos (usuario_email, recurso, regiao_local, nivel_dor, sintomas) 
                VALUES (%s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (
                dados.usuario_email,
                dados.recurso,
                dados.regiao_local,
                dados.nivel_dor,
                sintomas_str,
            ))
            conexao.commit()
            return {"ok": True, "mensagem": "Sessão de termoterapia salva no MySQL com sucesso!"}
    finally:
        conexao.close()


@app.get("/api/tratamentos/{email}")
def listar_tratamentos(email: str):
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            sql = "SELECT * FROM tratamentos WHERE usuario_email = %s ORDER BY id DESC"
            cursor.execute(sql, (email,))
            tratamentos = cursor.fetchall()
            return {"ok": True, "tratamentos": tratamentos}
    finally:
        conexao.close()


@app.delete("/api/tratamentos/{tratamento_id}")
def deletar_tratamento(tratamento_id: int):
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            sql = "DELETE FROM tratamentos WHERE id = %s"
            cursor.execute(sql, (tratamento_id,))
            conexao.commit()
            return {"ok": True, "mensagem": "Registro removido do MySQL com sucesso!"}
    finally:
        conexao.close()


@app.get("/api/relacoes")
def listar_relacoes():
    conexao = conectar_banco()
    try:
        with conexao.cursor() as cursor:
            cursor.execute("SELECT * FROM condicao_recurso")
            relacoes = cursor.fetchall()
            return {"ok": True, "relacoes": relacoes}
    finally:
        conexao.close()