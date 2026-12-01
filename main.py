import os
import base64                  
import requests                
import hashlib                 

from unidecode import unidecode
from pathlib import Path
from pydantic import BaseModel, Field

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from io import BytesIO, StringIO  # CAMBIO 4

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from typing import Optional


#Crear la app
app = FastAPI()

#Diccionario para almacenar usuarios
usuarios = {}  # CAMBIO 1

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_OWNER = os.getenv("GITHUB_OWNER")
GITHUB_REPO = os.getenv("GITHUB_REPO")
GITHUB_FILE = os.getenv("GITHUB_FILE")
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main")

#Endpoint raiz de saludo, metodo GET


#Construir la URL de GitHub
def github_url():
    return (
        f"https://api.github.com/repos/"
        f"{GITHUB_OWNER}/{GITHUB_REPO}/contents/"
        f"{GITHUB_FILE}"
    )


#Leer el CSV desde GitHub
def get_csv():

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }

    response = requests.get(
        github_url(),
        headers=headers,
        params={"ref": GITHUB_BRANCH}
    )

    if response.status_code != 200:
        raise HTTPException(
            status_code=500,
            detail="No se pudo leer el archivo desde GitHub"
        )

    data = response.json()

    content = base64.b64decode(data["content"]).decode("utf-8")

    df = pd.read_csv(StringIO(content))

    return df, data["sha"]

#Guardar el CSV actualizado en GitHub
def save_csv(df, sha):

    csv_content = df.to_csv(index=False)

    encoded_content = base64.b64encode(
        csv_content.encode("utf-8")
    ).decode("utf-8")

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }

    data = {
        "message": "Actualizar datos desde FastAPI",
        "content": encoded_content,
        "sha": sha,
        "branch": GITHUB_BRANCH
    }

    response = requests.put(
        github_url(),
        headers=headers,
        json=data
    )

    if response.status_code not in [200, 201]:
        raise HTTPException(
            status_code=500,
            detail="No se pudo guardar el archivo en GitHub"
        )

    return True


@app.get("/")
def saludo():
    return{"mensaje": "Bienvenido al proyecto final de computo en la nube"}


#Mostrar todas la polizas
@app.get("/Polizas")
def mostrar_db():

    data_base, sha = get_csv()  

    return data_base.to_dict(orient="records")  


#Obtener una póliza específica mediante su identificador.
@app.get("/quiero_poliza")
def hallar_poliza(id:int):  

    data_base, sha = get_csv()  
    fila = data_base[data_base["id"] == id]

    if fila.empty: 
        raise HTTPException(status_code=404, detail="Póliza no encontrada")

    return fila.to_dict(orient="records")  



#Filtrar pólizas por estado.
@app.get("/filtrar_por_estado") 
def poliza_estado(estado:str):

    data_base, sha = get_csv()  

    filtro = data_base[data_base["estado"].str.lower() == estado.lower()]

    if filtro.empty: 
        raise HTTPException(status_code=404, detail="No se encontraron pólizas en ese estado")

    return filtro.to_dict(orient="records")  



#Filtrar por tipo de seguro.

@app.get("/filtro")  # CAMBIO
def poliza_tipo_seguro(seguro: str):

    data_base, sha = get_csv()

    seguro_sin = unidecode(seguro).lower()

    resultado = data_base[data_base["tipo_seguro"].apply(unidecode).str.lower() == seguro_sin]

    if resultado.empty:
        raise HTTPException(status_code=404, detail=f"No se encontraron polizas con el tipo de seguro {seguro}")

    return resultado.to_dict(orient="records")

#To dict convierte DF en un dicionario, orient records lo convierte en una lista para que no se vea feo



#Permitir consultar pólizas dentro de un rango de edades.
@app.get("/consulta_polizas")  
def consultar(edad_min: int, edad_max: int):

    data_base, sha = get_csv()  #

    if edad_min <= edad_max:

        c1 = data_base["edad"] >= edad_min  
        c2 = data_base["edad"] <= edad_max  

        filtro = data_base[(c1) & (c2)]

        return filtro.to_dict(orient="records")

    raise HTTPException(status_code=422, detail="La edad mínima no puede ser mayor que la edad máxima")  



#Pydantic, validar datos
class Poliza(BaseModel):
    cliente_id: int = Field(gt=0)  #greater than
    edad: int = Field(ge=18, le=100) #greater than or equal, less than or equal
    sexo: str
    estado: str
    tipo_seguro: str
    prima_anual: float = Field(gt=0)
    suma_asegurada: float = Field(gt=0)
    siniestros: int = Field(ge=0)  
    ingreso_anual: float = Field(ge=0)  


#Pydantic para modificaciones parciales
class PolizaPATCH(BaseModel):
    cliente_id: Optional[int] = Field(default=None, gt=0)
    edad: Optional[int] = Field(default=None, ge=18, le=100)
    sexo: Optional[str] = None
    estado: Optional[str] = None
    tipo_seguro: Optional[str] = None
    prima_anual: Optional[float] = Field(default=None, gt=0)
    suma_asegurada: Optional[float] = Field(default=None, gt=0)
    siniestros: Optional[int] = Field(default=None, ge=0)
    ingreso_anual: Optional[float] = Field(default=None, ge=0)


#Pydantic para validar usuarios
class Usuario(BaseModel):
    usuario: str = Field(min_length=1)
    password: str = Field(min_length=1)


#Registrar una nueva póliza
@app.post("/polizas")
def crear_poliza(poliza: Poliza):

    data_base, sha = get_csv() 

    if data_base.empty:  # por si no hay nada, el nuevo id es 1 dah
        nuevo_id = 1
    else:
        nuevo_id = int(data_base["id"].max()) + 1

    nueva_poliza = poliza.model_dump()  # model_dump() sirve para convertir un objeto de Pydantic en un diccionario de Python.

    nueva_poliza["id"] = nuevo_id 

    data_base = pd.concat(  # unir dos df, ignore indetx = True , hace que Pandas vuelva a ordenar los índices del DataFrame.
        [data_base, pd.DataFrame([nueva_poliza])],
        ignore_index=True
    )

    save_csv(data_base, sha)  # guardar

    return {
        "mensaje": "Póliza registrada correctamente",
        "poliza": nueva_poliza
    }

    


#Reemplazar una póliza completa
@app.put("/polizas/{id}") 
def reemplazar_poliza(id: int, poliza: Poliza):  #heredarrrBASEMODEL

    data_base, sha = get_csv() 
    filtro = data_base["id"] == id

    if not filtro.any():  #si ninguna póliza coincide con el ID, mostramos un error 404.
        raise HTTPException(status_code=404, detail="Póliza no encontrada")

    nuevos_datos = poliza.model_dump()  #model_dump() sirve para convertir un objeto de Pydantic en un diccionario de Python.


    for columna_a_modificar, valor_nuevo in nuevos_datos.items():# .items() permite recorrer las claves y los valores de un diccionario.
        data_base.loc[data_base["id"] == id, columna_a_modificar] = valor_nuevo

    save_csv(data_base, sha)  

    return {
        "mensaje": "Póliza reemplazada correctamente",
        "id": id
    }

    


#Modificar parcialmente una póliza
@app.patch("/polizas/{id}")
def modificar_poliza(id: int, poliza: PolizaPATCH):

    data_base, sha = get_csv()

    filtro = data_base["id"] == id

    if not filtro.any():#.any() sirve para verificar si al menos un elemento es verdadero 
        raise HTTPException(status_code=404, detail="Póliza no encontrada")

    nuevos_datos = poliza.model_dump(exclude_none=True) #exclude_none excluye del diccionario los campos que no tienen nada

    if not nuevos_datos: 
        raise HTTPException(status_code=400, detail="No cambiaste NADA")

    for columna_a_modificar, valor_nuevo in nuevos_datos.items():
        data_base.loc[data_base["id"] == id, columna_a_modificar] = valor_nuevo

    save_csv(data_base, sha)

    return {
        "mensaje": "Póliza modificada correctamente",
        "del id": id,
        "cambios": nuevos_datos
    }


#Eliminar una póliza
@app.delete("/polizas/{id}")
def eliminar_poliza(id:int):

    data_base, sha = get_csv()

    filtro = data_base["id"] == id

    if not filtro.any(): #significa si no existe ninguna póliza con ese ID manda error
        raise HTTPException(status_code=404, detail="Póliza no encontrada")

    data_base = data_base[data_base["id"] != id] 
    save_csv(data_base, sha)

    return {
        "mensaje": "Póliza eliminada correctamente",
        "id": id
    }

#Registrar usuarios
@app.post("/registro")
def registrar_usuario(datos: Usuario):

    if datos.usuario in usuarios:
        raise HTTPException(status_code=409, detail="El usuario ya existe")

    password_hash = hashlib.sha256(datos.password.encode()).hexdigest()

    usuarios[datos.usuario] = password_hash

    return {
        "mensaje": "Usuario registrado correctamente",
        "usuario": datos.usuario
    }


#Inicio de sesión
@app.post("/login")
def iniciar_sesion(datos: Usuario):

    if datos.usuario not in usuarios:
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    password_hash = hashlib.sha256(datos.password.encode()).hexdigest()

    if usuarios[datos.usuario] != password_hash:
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    return {
        "mensaje": "Inicio de sesión exitoso",
        "usuario": datos.usuario
    }

#Pandasssss
#Prima promedio por tipo de seguro
@app.get("/prima_promedio_tipo")
def prima_promedio_tipo():

    data_base, sha = get_csv()

    resultado = data_base.groupby("tipo_seguro")["prima_anual"].mean()

    return resultado.to_dict()


#Número de pólizas por tipo de seguro
@app.get("/numero_polizas_tipo")
def numero_polizas_tipo():

    data_base, sha = get_csv()

    resultado = data_base.groupby("tipo_seguro")["id"].count()

    return resultado.to_dict()


#Total de siniestros por tipo de seguro
@app.get("/siniestros_tipo")
def siniestros_tipo():

    data_base, sha = get_csv()

    resultado = data_base.groupby("tipo_seguro")["siniestros"].sum()

    return resultado.to_dict()



#Prima promedio por estado
@app.get("/prima_promedio_estado")
def prima_promedio_estado():

    data_base, sha = get_csv()

    resultado = data_base.groupby("estado")["prima_anual"].mean()

    return resultado.to_dict()

#Suma asegurada promedio por tipo de seguro
@app.get("/suma_asegurada_promedio")
def suma_asegurada_promedio():

    data_base, sha = get_csv()

    resultado = data_base.groupby("tipo_seguro")["suma_asegurada"].mean()

    return resultado.to_dict()

#Frecuencia de siniestros por tipo de seguro
@app.get("/frecuencia_siniestros")  # es formula actuarial = Frecuencias = total de siniestros/numero de polizas
def frecuencia_siniestros():

    data_base, sha = get_csv()

    total_siniestros = data_base.groupby("tipo_seguro")["siniestros"].sum()

    total_polizas = data_base.groupby("tipo_seguro")["id"].count()

    frecuencia = total_siniestros / total_polizas

    return frecuencia.to_dict()

#Endpoint de riesgo
#Análisis de riesgo actuarial
@app.get("/analisis_riesgo")
def analisis_riesgo(seguro: str):

    data_base, sha = get_csv()

    seguro_sin = unidecode(seguro).lower()

    filtro = data_base[data_base["tipo_seguro"].apply(unidecode).str.lower() == seguro_sin]

    if filtro.empty:
        raise HTTPException(status_code=404, detail="No se encontraron pólizas")

    numero_polizas = len(filtro)

    prima_promedio = filtro["prima_anual"].mean()

    total_siniestros = filtro["siniestros"].sum()

    frecuencia = total_siniestros / numero_polizas

    suma_promedio = filtro["suma_asegurada"].mean()

    return {
        "tipo_seguro": seguro,
        "numero_polizas": numero_polizas,
        "prima_promedio": float(prima_promedio),
        "total_siniestros": int(total_siniestros),
        "frecuencia_siniestros": float(frecuencia),
        "suma_asegurada_promedio": float(suma_promedio)
    }

#Graficas json
#Gráfica de prima promedio en JSON
@app.get("/grafica_primas")
def grafica_primas():

    data_base, sha = get_csv()
    resultado = data_base.groupby("tipo_seguro")["prima_anual"].mean()

    return {
        "tipo_grafica": "barras",
        "x": resultado.index.tolist(),
        "y": resultado.tolist()
    }


#Gráfica de siniestros por estado en JSON
@app.get("/grafica_siniestros")
def grafica_siniestros():

    data_base, sha = get_csv()
    resultado = data_base.groupby("estado")["siniestros"].sum()

    return {
        "tipo_grafica": "barras",
        "x": resultado.index.tolist(),
        "y": resultado.tolist()
    }


#Gráfica de dispersión en JSON
@app.get("/grafica_edad_prima")
def grafica_edad_prima():

    data_base, sha = get_csv()

    return {
        "tipo_grafica": "dispersion",
        "x": data_base["edad"].tolist(),
        "y": data_base["prima_anual"].tolist()
    }


#Graficas mathplotlib
#Gráfica visual de prima promedio por tipo de seguro
@app.get("/grafica_primas_imagen")
def grafica_primas_imagen():

    data_base, sha = get_csv()
    resultado = data_base.groupby("tipo_seguro")["prima_anual"].mean()
    fig, ax = plt.subplots()

    ax.bar(resultado.index, resultado.values)

    ax.set_title("Prima promedio por tipo de seguro")
    ax.set_xlabel("Tipo de seguro")
    ax.set_ylabel("Prima promedio")

    fig.tight_layout()
    buffer = BytesIO()
    fig.savefig(buffer, format="png")
    plt.close(fig)
    buffer.seek(0)

    return StreamingResponse(buffer, media_type="image/png")



#Gráfica de siniestros por estado
@app.get("/grafica_siniestros_imagen")
def grafica_siniestros_imagen():

    data_base, sha = get_csv()
    resultado = data_base.groupby("estado")["siniestros"].sum()
    fig, ax = plt.subplots()
    ax.bar(resultado.index, resultado.values)
    ax.set_title("Total de siniestros por estado")
    ax.set_xlabel("Estado")
    ax.set_ylabel("Total de siniestros")

    plt.xticks(rotation=45)

    fig.tight_layout()

    buffer = BytesIO()
    fig.savefig(buffer, format="png")
    plt.close(fig)
    buffer.seek(0)

    return StreamingResponse(buffer, media_type="image/png")

#Gráfica de dispersión de edad contra prima anual
@app.get("/grafica_edad_prima_imagen")
def grafica_edad_prima_imagen():

    data_base, sha = get_csv()

    fig, ax = plt.subplots()

    ax.scatter(data_base["edad"], data_base["prima_anual"])

    ax.set_title("Edad contra prima anual")
    ax.set_xlabel("Edad")
    ax.set_ylabel("Prima anual")
    fig.tight_layout()
    buffer = BytesIO()
    fig.savefig(buffer, format="png")
    plt.close(fig)
    buffer.seek(0)

    return StreamingResponse(buffer, media_type="image/png")

#Resumen general
@app.get("/resumen_general")
def resumen_general():

    data_base, sha = get_csv()

    if data_base.empty:
        raise HTTPException(status_code=404, detail="No hay pólizas registradas")

    total_polizas = len(data_base)
    prima_promedio = data_base["prima_anual"].mean()
    total_primas = data_base["prima_anual"].sum()
    total_siniestros = data_base["siniestros"].sum()
    frecuencia = total_siniestros / total_polizas
    distribucion = data_base.groupby("tipo_seguro")["id"].count()

    return {
        "total_polizas": total_polizas,
        "prima_promedio": float(prima_promedio),
        "total_primas": float(total_primas),
        "total_siniestros": int(total_siniestros),
        "frecuencia_siniestros": float(frecuencia),
        "distribucion_tipo_seguro": distribucion.to_dict()
    }

# identificar polizas con alto indice de siniestro
@app.get("/alta_siniestralidad")
def alta_siniestralidad(siniestros_min: int):

    data_base, sha = get_csv()

    if siniestros_min < 0:
        raise HTTPException(status_code=422, detail="El número de siniestros no puede ser negativo")

    if data_base.empty:
        raise HTTPException(status_code=404, detail="No hay pólizas registradas")

    filtro = data_base[data_base["siniestros"] >= siniestros_min]

    total_polizas = len(data_base)

    polizas_identificadas = len(filtro)

    porcentaje = (polizas_identificadas / total_polizas) * 100

    if filtro.empty:
        prima_promedio = None
    else:
        prima_promedio = float(filtro["prima_anual"].mean())

    return {
        "siniestros_minimos": siniestros_min,
        "total_polizas": total_polizas,
        "polizas_identificadas": polizas_identificadas,
        "porcentaje_cartera": porcentaje,
        "prima_promedio": prima_promedio,
        "polizas": filtro.to_dict(orient="records")
    }