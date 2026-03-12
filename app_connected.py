
from flask import Flask, request, jsonify
from flask_cors import CORS
from sqlalchemy import create_engine, Column, Integer, String, Float, Date
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime, date
import json

app = Flask(__name__)
CORS(app)

# Base de datos
engine = create_engine("sqlite:///seminarios.db", connect_args={"check_same_thread": False})
Base = declarative_base()
Session = sessionmaker(bind=engine)

# Tablas
class Evaluado(Base):
    __tablename__ = "evaluados"
    id = Column(Integer, primary_key=True)
    nombre = Column(String)
    proyecto = Column(String)
    programa = Column(String)         # 'maestria' | 'doctorado' (frontend normalizado)
    seminario = Column(String)        # 'Protocolo' | 'Primer avance' | 'Segundo avance' | 'Culminación'
    fecha = Column(String, default=lambda: date.today().isoformat())  # 'YYYY-MM-DD'
    hora = Column(String, default="10:00")

class Evaluacion(Base):
    __tablename__ = "evaluaciones"
    id = Column(Integer, primary_key=True)
    evaluado_id = Column(Integer)     # Id del evaluado (FK lógica)
    evaluador = Column(String)
    rol = Column(String)              # 'Profesor' | 'Alumno' | 'Externo'
    proyecto = Column(String)
    programa = Column(String)         # 'maestria' | 'doctorado'
    tipo = Column(String)             # seminario
    fecha = Column(String, default=lambda: datetime.now().strftime('%Y-%m-%d %H:%M'))
    calificacion = Column(Float, default=0.0)
    comentarios = Column(String)
    respuestas = Column(String)       # JSON (clave->valor)

Base.metadata.create_all(engine)

# ====== Endpoints ======
@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json(force=True, silent=True) or {}
    role = data.get('role', 'profesor')
    return jsonify({
        'ok': True,
        'token': '123456',
        'user': { 'name': 'Profesor Demo', 'role': role }
    })

@app.route('/api/evaluado', methods=['POST'])
def guardar_evaluado():
    # Permite cargar agenda (1 registro = 1 evento en el calendario)
    data = request.get_json(force=True, silent=True) or {}
    s = Session()
    nuevo = Evaluado(
        nombre = data.get('nombre', ''),
        proyecto = data.get('proyecto', ''),
        programa = data.get('programa', ''),
        seminario = data.get('seminario', ''),
        fecha = data.get('fecha', date.today().isoformat()),
        hora = data.get('hora', '10:00'),
    )
    s.add(nuevo)
    s.commit()
    return jsonify({ 'ok': True, 'id': nuevo.id, 'mensaje': 'Evaluado guardado' })

@app.route('/api/evaluados', methods=['GET'])
def obtener_evaluados():
    # Lista completa (útil para depuración)
    s = Session()
    evaluados = s.query(Evaluado).all()
    return jsonify([
        {
            'id': e.id,
            'nombre': e.nombre,
            'proyecto': e.proyecto,
            'programa': e.programa,
            'seminario': e.seminario,
            'fecha': e.fecha,
            'hora': e.hora,
        } for e in evaluados
    ])

@app.route('/api/agenda', methods=['GET'])
def agenda_por_dia():
    iso = request.args.get('date')  # YYYY-MM-DD
    s = Session()
    q = s.query(Evaluado)
    if iso:
        q = q.filter(Evaluado.fecha == iso)
    items = [{
        'id': e.id,
        'participante': e.nombre,
        'programa': e.programa,
        'tipo': e.seminario,
        'titulo': e.proyecto,
        'hora': e.hora,
    } for e in q.order_by(Evaluado.hora.asc()).all()]
    return jsonify({ 'ok': True, 'items': items })

@app.route('/api/historial', methods=['GET'])
def historial():
    eid = request.args.get('evaluadoId')
    s = Session()
    q = s.query(Evaluacion)
    if eid:
        q = q.filter(Evaluacion.evaluado_id == int(eid))
    items = [{
        'tipo': ev.tipo,
        'fecha': ev.fecha,
        'calificacion': ev.calificacion,
        'comentarios': ev.comentarios or ''
    } for ev in q.order_by(Evaluacion.id.desc()).all()]
    return jsonify({ 'ok': True, 'items': items })

@app.route('/api/evaluaciones', methods=['POST'])
def guardar_evaluacion():
    # Front envía { fila, comentarios }
    payload = request.get_json(force=True, silent=True) or {}
    fila = payload.get('fila', {})
    comentarios = payload.get('comentarios')

    # Extras calculados
    def val(clave):
        v = fila.get(clave)
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    # Construir evaluacion
    evaluado_id = None
    try:
        evaluado_id = int(fila.get('Evaluado - ID') or 0)
    except Exception:
        evaluado_id = None

    # Calcular calificación normalizada a 10 (P1..P8 escala 10, P9..P12 escala 5)
    valores = []
    for i in range(1,13):
        v = val(f"P{i} ")
        if v is None:
            # intentar por texto completo
            k = next((k for k in fila.keys() if k.startswith(f"P{i} ")), None)
            if k:
                try:
                    v = float(fila[k])
                except Exception:
                    v = None
        valores.append(v if v is not None else 0.0)
    # normalización
    norm = 0.0
    for idx, v in enumerate(valores, start=1):
        if idx <= 8:       # 1..8 escala 10
            norm += max(0.0, min(10.0, v))
        else:              # 9..12 escala 5 -> *2 a escala 10
            norm += max(0.0, min(5.0, v)) * 2.0
    calificacion = round(norm / 12.0, 1)

    ev = Evaluacion(
        evaluado_id = evaluado_id,
        evaluador    = fila.get('Evaluador - Nombre',''),
        rol          = fila.get('Evaluador - Rol',''),
        proyecto     = fila.get('Título del proyecto',''),
        programa     = 'maestria' if 'Maestr' in (fila.get('Programa') or '') else ('doctorado' if 'Doctor' in (fila.get('Programa') or '') else ''),
        tipo         = fila.get('Tipo de seminario',''),
        calificacion = calificacion,
        comentarios  = comentarios or '',
        respuestas   = json.dumps({k:v for k,v in fila.items() if k.startswith('P')})
    )
    s = Session()
    s.add(ev)
    s.commit()

    return jsonify({ 'ok': True, 'id': ev.id })

if __name__ == '__main__':
    app.run(debug=True)
