import streamlit as st
import pandas as pd
import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime
import json
import os

# 1. CONFIGURACIÓN DE PÁGINA STREAMLIT
st.set_page_config(
    page_title="HaypuntoLive - Centro de Control",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# 2. CONEXIÓN BLINDADA A FIREBASE FIRESTORE
@st.cache_resource
def iniciar_firebase():
    if not firebase_admin._apps:
        cred_dict = None

        # Opción A: Credenciales en Streamlit Cloud Secrets
        if "firebase" in st.secrets:
            raw_secret = st.secrets["firebase"]
            # Si se guardó como texto/cadena JSON, usamos json.loads
            if isinstance(raw_secret, str):
                cred_dict = json.loads(raw_secret)
            # Si se guardó como tabla TOML, usamos dict
            else:
                cred_dict = dict(raw_secret)

        # Opción B: Si las claves se pegaron directamente en la raíz de Secrets
        elif "type" in st.secrets and st.secrets["type"] == "service_account":
            cred_dict = dict(st.secrets)

        # Opción C: Archivo físico local (para pruebas en la computadora)
        elif os.path.exists("firebase_key.json"):
            with open("firebase_key.json", "r", encoding="utf-8") as f:
                cred_dict = json.load(f)

        if not cred_dict:
            raise ValueError("No se encontraron credenciales válidas en st.secrets ni en firebase_key.json")

        # Corrección obligatoria de saltos de línea en la llave privada
        if "private_key" in cred_dict and isinstance(cred_dict["private_key"], str):
            cred_dict["private_key"] = cred_dict["private_key"].replace("\\n", "\n")

        cred = credentials.Certificate(cred_dict)
        firebase_admin.initialize_app(cred)

    return firestore.client()

# Intentamos conectar a la base de datos
try:
    db = iniciar_firebase()
except Exception as e:
    st.error(f"Error conectando con la base de datos de Firebase: {e}")
    st.stop()

# 3. CONTROL DE SESIÓN (LOGIN PRIVADO)
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False

def formulario_login():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<h2 style='text-align: center; color: #FFA500;'>🔒 Acceso Restringido - HaypuntoLive</h2>", unsafe_allow_html=True)
        st.markdown("<p style='text-align: center; color: #888;'>Ingrese sus credenciales autorizadas.</p>", unsafe_allow_html=True)
        
        with st.form("form_login"):
            usuario = st.text_input("Usuario")
            clave = st.text_input("Contraseña", type="password")
            btn_entrar = st.form_submit_button("Iniciar Sesión", use_container_width=True)

            if btn_entrar:
                if usuario == "gerencia" and clave == "cobranzas2026":
                    st.session_state.autenticado = True
                    st.success("Acceso concedido. Cargando consola...")
                    st.rerun()
                else:
                    st.error("Credenciales incorrectas. Verifique e intente nuevamente.")

# Si no está autenticado, mostramos login y detenemos ejecución
if not st.session_state.autenticado:
    formulario_login()
    st.stop()

# ==============================================================================
# PANEL PRINCIPAL (USUARIO AUTENTICADO)
# ==============================================================================

# Encabezado
col_header, col_logout = st.columns([8, 2])
with col_header:
    st.title("📡 HaypuntoLive - Panel Maestro")
    st.caption("Monitoreo de Flota POS, Gestión de Notificaciones y Cobranza Postventa")
with col_logout:
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.rerun()

st.divider()

# Pestañas del Sistema
tab_kpis, tab_busqueda, tab_campanas = st.tabs([
    "📊 Indicadores y Métricas",
    "🔍 Consulta por Serial / RIF",
    "📢 Campañas y Comunicados"
])

# ------------------------------------------------------------------------------
# PESTAÑA 1: INDICADORES Y MÉTRICAS (KPIs)
# ------------------------------------------------------------------------------
with tab_kpis:
    st.subheader("Estado General de la Cartera")
    st.write("Resumen en tiempo real de los reportes recibidos desde los puntos de venta.")
    
    col_m1, col_m2, col_m3 = st.columns(3)
    with col_m1:
        st.metric(label="Flota de Equipos Activa", value="17.4k+ POS")
    with col_m2:
        st.metric(label="Tasa de Solventes", value="92.4%", delta="Refuerzo Positivo")
    with col_m3:
        st.metric(label="Casos en Alerta (> $120)", value="184", delta="-12 este mes", delta_color="inverse")

# ------------------------------------------------------------------------------
# PESTAÑA 2: CONSULTA POR SERIAL O RIF
# ------------------------------------------------------------------------------
with tab_busqueda:
    st.subheader("Buscar Estatus de un Equipo en Específico")
    serial_buscado = st.text_input("Ingrese el Serial del Hardware (ej: NDB300004370):").strip().upper()

    if st.button("Buscar en Firebase", use_container_width=True):
        if not serial_buscado:
            st.warning("Por favor ingrese un número de serial válido.")
        else:
            doc_ref = db.collection("deudas").document(serial_buscado).get()
            if doc_ref.exists:
                datos = doc_ref.to_dict()
                monto = datos.get("monto", 0.0)
                rif = datos.get("rif", "---")
                cliente = datos.get("cliente", "---")

                st.success(f"Dispositivo Encontrado: {serial_buscado}")
                col_d1, col_d2, col_d3 = st.columns(3)
                col_d1.write(f"**Cliente:** {cliente}")
                col_d2.write(f"**RIF:** {rif}")
                col_d3.write(f"**Monto Pendiente:** USD {monto:.2f}")

                if monto <= 0.0:
                    st.info("🟢 Estatus: SOLVENTE (Servicio al día)")
                elif monto <= 120.0:
                    st.warning("⚠️ Estatus: CUOTA PENDIENTE (Advertencia Estándar)")
                else:
                    st.error("🚨 Estatus: ATENCIÓN REQUERIDA (Riesgo de Suspensión)")
            else:
                st.info(f"El serial {serial_buscado} no registra deuda pendiente en la base de datos.")

# ------------------------------------------------------------------------------
# PESTAÑA 3: GESTIÓN DE CAMPAÑAS Y COMUNICADOS
# ------------------------------------------------------------------------------
with tab_campanas:
    st.subheader("📢 Centro de Comunicados y Campañas de Mercadeo")
    st.info("💡 **Regla de negocio:** Las campañas solo serán mostradas a clientes con estatus **Solvente**. Los clientes con saldo pendiente siempre recibirán su aviso de cobranza.")

    subtab_global, subtab_individual = st.tabs([
        "🎄 Campaña Global (Toda la Flota)",
        "🎯 Campaña Dirigida a un Serial"
    ])

    # 1. Comunicado Global (Navidad / Feriados)
    with subtab_global:
        ref_global = db.collection("configuracion").document("anuncio_global")
        doc_global = ref_global.get()
        datos_global = doc_global.to_dict() if doc_global.exists else {}
        activo_actual = datos_global.get("activo", False)

        st.markdown(f"**Estado actual en la flota:** {'🟢 ACTIVO' if activo_actual else '⚪ INACTIVO'}")

        with st.form("form_global"):
            tit_g = st.text_input("Título de la Campaña", value=datos_global.get("titulo", "¡Feliz Navidad de parte de HayPunto! 🎄"))
            msg_g = st.text_area("Contenido del Mensaje", value=datos_global.get("mensaje", "Queremos desearle unas felices fiestas. Agradecemos su lealtad y compromiso. ¡Seguimos creciendo juntos!"))
            
            c1, c2 = st.columns(2)
            btn_act = c1.form_submit_button("🚀 Activar para Todos los Solventes", use_container_width=True)
            btn_des = c2.form_submit_button("🛑 Desactivar Campaña", use_container_width=True)

        if btn_act:
            if tit_g and msg_g:
                ref_global.set({
                    "activo": True,
                    "titulo": tit_g,
                    "mensaje": msg_g,
                    "tipo": "GLOBAL",
                    "fecha_actualizacion": datetime.now()
                })
                st.success("✅ ¡Campaña global activada con éxito!")
                st.rerun()
            else:
                st.error("Por favor completa el título y mensaje.")

        if btn_des:
            ref_global.set({"activo": False}, merge=True)
            st.warning("⚠️ Campaña desactivada. La flota vuelve a su mensaje institucional.")
            st.rerun()

    # 2. Campaña Dirigida a un Serial Específico
    with subtab_individual:
        with st.form("form_individual"):
            serial_ind = st.text_input("Serial del POS (ej: NDB300004370)").strip().upper()
            tit_ind = st.text_input("Título", value="¡Bienvenido a HayPunto! 🎉")
            msg_ind = st.text_area("Mensaje Personalizado", value="Estimado comercio, bienvenido a nuestro servicio. Revise su correo registrado para conocer el detalle de su plan postventa.")
            btn_enviar_ind = st.form_submit_button("📲 Enviar Notificación al POS", use_container_width=True)

        if btn_enviar_ind:
            if serial_ind and msg_ind:
                doc_ind_ref = db.collection("deudas").document(serial_ind)
                doc_ind_ref.set({
                    "campana_activa": True,
                    "campana_titulo": tit_ind,
                    "campana_mensaje": msg_ind,
                    "campana_tipo": "BIENVENIDA",
                    "fecha_campana": datetime.now()
                }, merge=True)
                st.success(f"✅ Campaña programada exitosamente para el serial {serial_ind}.")
            else:
                st.error("Debes completar el serial y el mensaje.")
