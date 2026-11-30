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

# 2. TABLA CORPORATIVA DE USUARIOS AUTORIZADOS
USUARIOS_AUTORIZADOS = {
    "admin": "haypunto2026",
    "jtovar": "jtovar2026*",
    "cobranza": "cobranza2026",
    "coordinador": "pos2026"
}

# 3. CONEXIÓN BLINDADA A FIREBASE FIRESTORE
@st.cache_resource
def iniciar_firebase():
    if not firebase_admin._apps:
        cred_dict = None

        if "firebase" in st.secrets:
            raw_secret = st.secrets["firebase"]
            if isinstance(raw_secret, str):
                cred_dict = json.loads(raw_secret)
            else:
                cred_dict = dict(raw_secret)
        elif "type" in st.secrets and st.secrets["type"] == "service_account":
            cred_dict = dict(st.secrets)
        elif os.path.exists("firebase_key.json"):
            with open("firebase_key.json", "r", encoding="utf-8") as f:
                cred_dict = json.load(f)

        if not cred_dict:
            raise ValueError("No se encontraron credenciales válidas en st.secrets ni en firebase_key.json")

        if "private_key" in cred_dict and isinstance(cred_dict["private_key"], str):
            cred_dict["private_key"] = cred_dict["private_key"].replace("\\n", "\n")

        cred = credentials.Certificate(cred_dict)
        firebase_admin.initialize_app(cred)

    return firestore.client()

try:
    db = iniciar_firebase()
except Exception as e:
    st.error(f"Error conectando con la base de datos de Firebase: {e}")
    st.stop()

# 4. FUNCIONES DE CONSULTA REAL A FIREBASE (CON CACHÉ DE 60 SEGUNDOS)
@st.cache_data(ttl=60)
def cargar_datos_cartera():
    docs = db.collection("deudas").stream()
    registros = []
    for doc in docs:
        serial_id = doc.id.strip().upper()
        # Ignoramos si el ID del documento es una fila de sumatoria del Excel
        if serial_id in ["TOTAL", "TOTAL:", "SUBTOTAL"]:
            continue
            
        d = doc.to_dict()
        d["serial"] = doc.id
        d["monto"] = float(d.get("monto", 0.0) or 0.0)
        d["cliente"] = d.get("cliente", "Sin nombre")
        d["rif"] = d.get("rif", "---")
        d["cuotas"] = d.get("cuotas", 0)
        registros.append(d)
    return pd.DataFrame(registros)
def cargar_historial_notificaciones():
    docs = db.collection("historial_notificaciones").order_by(
        "fecha_hora", direction=firestore.Query.DESCENDING
    ).limit(100).stream()
    historial = []
    for doc in docs:
        h = doc.to_dict()
        fecha = h.get("fecha_hora")
        fecha_str = fecha.strftime("%d/%m/%Y %H:%M:%S") if hasattr(fecha, "strftime") else "Reciente"
        historial.append({
            "Fecha y Hora": fecha_str,
            "Serial POS": h.get("serial", "---"),
            "RIF": h.get("rif", "---"),
            "Evento / Notificación": h.get("tipo_notificacion", "---")
        })
    return pd.DataFrame(historial)

# 5. CONTROL DE SESIÓN (LOGIN PRIVADO)
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
if "usuario_activo" not in st.session_state:
    st.session_state.usuario_activo = ""

def formulario_login():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<h2 style='text-align: center; color: #FFA500;'>🔒 Acceso Restringido - HaypuntoLive</h2>", unsafe_allow_html=True)
        st.markdown("<p style='text-align: center; color: #888;'>Ingrese con su usuario y contraseña autorizados.</p>", unsafe_allow_html=True)
        
        with st.form("form_login"):
            usuario_input = st.text_input("Usuario")
            clave_input = st.text_input("Contraseña", type="password")
            btn_entrar = st.form_submit_button("Iniciar Sesión", use_container_width=True)

            if btn_entrar:
                user_limpio = usuario_input.strip().lower()
                clave_limpia = clave_input.strip()

                if user_limpio in USUARIOS_AUTORIZADOS and USUARIOS_AUTORIZADOS[user_limpio] == clave_limpia:
                    st.session_state.autenticado = True
                    st.session_state.usuario_activo = user_limpio
                    st.rerun()
                else:
                    st.error("Credenciales incorrectas. Verifique su usuario o contraseña.")

if not st.session_state.autenticado:
    formulario_login()
    st.stop()

# ==============================================================================
# PANEL PRINCIPAL (USUARIO AUTENTICADO)
# ==============================================================================

col_header, col_refresh, col_logout = st.columns([6, 2, 2])
with col_header:
    st.title("📡 HaypuntoLive - Panel Maestro")
    st.caption(f"Sesión activa: **{st.session_state.usuario_activo.upper()}** | Monitoreo de Flota POS y Notificaciones")
with col_refresh:
    if st.button("🔄 Actualizar Datos", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
with col_logout:
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.session_state.usuario_activo = ""
        st.rerun()

st.divider()

tab_kpis, tab_busqueda, tab_campanas = st.tabs([
    "📊 Indicadores y Métricas",
    "🔍 Consulta por Serial / RIF",
    "📢 Campañas y Comunicados"
])

# ------------------------------------------------------------------------------
# PESTAÑA 1: INDICADORES Y MÉTRICAS REALES EN VIVO
# ------------------------------------------------------------------------------
with tab_kpis:
    st.subheader("Estado General de la Cartera (Datos en Tiempo Real)")
    
    with st.spinner("Sincronizando registros desde Firebase..."):
        df_cartera = cargar_datos_cartera()
        df_historial = cargar_historial_notificaciones()

    if not df_cartera.empty:
        total_registrados = len(df_cartera)
        solventes_bd = len(df_cartera[df_cartera["monto"] <= 0])
        deuda_leve = len(df_cartera[(df_cartera["monto"] > 0) & (df_cartera["monto"] <= 120)])
        deuda_grave = len(df_cartera[df_cartera["monto"] > 120])
        monto_total_usd = df_cartera["monto"].sum()

        # Tarjetas Ejecutivas Reales
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Deuda Total en Cartera", f"USD ${monto_total_usd:,.2f}")
        c2.metric("Deuda Leve (≤ $120)", f"{deuda_leve:,} POS", delta="Aviso preventivo", delta_color="off")
        c3.metric("Alerta Grave (> $120)", f"{deuda_grave:,} POS", delta="Riesgo suspensión", delta_color="inverse")
        c4.metric("Solventes en BD", f"{solventes_bd:,} POS", delta="Al día 🟢")

        st.divider()

        # Gráfica de distribución y Tabla de Top Deudores
        col_graf, col_top = st.columns([1, 1])

        with col_graf:
            st.markdown("#### Distribución de Estatus en Base de Datos")
            df_chart = pd.DataFrame({
                "Categoría": ["Solventes ($0)", "Cuota Pendiente (≤ $120)", "Mora Grave (> $120)"],
                "Cantidad de POS": [solventes_bd, deuda_leve, deuda_grave]
            }).set_index("Categoría")
            st.bar_chart(df_chart, color="#FFA500")

        with col_top:
            st.markdown("#### Top 10 Comercios con Mayor Saldo Pendiente")
            df_deudores = df_cartera[df_cartera["monto"] > 0].sort_values(by="monto", ascending=False).head(10)
            if not df_deudores.empty:
                st.dataframe(
                    df_deudores[["serial", "cliente", "rif", "cuotas", "monto"]].rename(
                        columns={"serial": "Serial", "cliente": "Comercio", "rif": "RIF", "cuotas": "Cuotas", "monto": "Deuda (USD)"}
                    ),
                    use_container_width=True,
                    hide_index=True
                )
            else:
                st.success("¡No hay comercios con deuda pendiente!")

        # Descarga rápida de reporte Excel/CSV
        csv_cartera = df_cartera.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 Descargar Reporte Completo de Cartera (CSV)",
            data=csv_cartera,
            file_name=f"cartera_haypunto_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv"
        )
    else:
        st.info("Aún no hay registros cargados en la colección 'deudas' de Firebase.")

    st.divider()

    # Auditoría en tiempo real de los reportes que envían los POS desde la calle
    st.markdown("#### 📡 Últimas Notificaciones y Verificaciones Reportadas por los POS")
    if not df_historial.empty:
        st.dataframe(df_historial, use_container_width=True, hide_index=True)
    else:
        st.caption("No hay registros recientes en el historial de notificaciones.")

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
                monto = float(datos.get("monto", 0.0) or 0.0)
                rif = datos.get("rif", "---")
                cliente = datos.get("cliente", "---")
                campana_act = datos.get("campana_activa", False)

                st.success(f"Dispositivo Encontrado: {serial_buscado}")
                col_d1, col_d2, col_d3 = st.columns(3)
                col_d1.write(f"**Cliente:** {cliente}")
                col_d2.write(f"**RIF:** {rif}")
                col_d3.write(f"**Monto Pendiente:** USD {monto:.2f}")

                if monto <= 0.0:
                    st.info("🟢 Estatus: SOLVENTE (Servicio al día)")
                    if campana_act:
                        st.caption(f"📢 Campaña asignada: **{datos.get('campana_titulo', '')}** — {datos.get('campana_mensaje', '')}")
                elif monto <= 120.0:
                    st.warning("⚠️ Estatus: CUOTA PENDIENTE (Advertencia Estándar)")
                else:
                    st.error("🚨 Estatus: ATENCIÓN REQUERIDA (Riesgo de Suspensión)")
            else:
                st.info(f"El serial {serial_buscado} no registra deuda pendiente en la base de datos (Estatus Solvente).")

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
