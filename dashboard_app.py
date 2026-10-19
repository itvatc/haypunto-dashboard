import streamlit as st
import pandas as pd
from datetime import datetime
from firebase_admin import firestore

def seccion_gestion_campanas(db):
    """
    Pestaña ejecutiva dentro del Dashboard para gestionar campañas
    masivas (Navidad) y específicas (Bienvenidas a seriales).
    """
    st.subheader("📢 Centro de Comunicados y Campañas al POS")
    st.write(
        "Recuerda: Los mensajes solo serán entregados a terminales que se encuentren **al día (Solventes)**. "
        "Si un terminal presenta mora, el sistema priorizará la notificación de cobranza."
    )

    tab_global, tab_excel, tab_individual = st.tabs([
        "🎄 Campaña Global (Toda la Flota)",
        "📁 Cargar Excel de Bienvenidas",
        "🎯 Mensaje a Serial Específico"
    ])

    # -------------------------------------------------------------
    # 1. CAMPAÑA GLOBAL (NAVIDAD / COMUNICADOS MASIVOS)
    # -------------------------------------------------------------
    with tab_global:
        st.markdown("#### Activar / Desactivar Anuncio a Nivel Nacional")
        
        # Consultamos el estado actual del anuncio global en Firestore
        ref_global = db.collection("configuracion").document("anuncio_global")
        doc_global = ref_global.get()
        datos_global = doc_global.to_dict() if doc_global.exists else {}

        activo_actual = datos_global.get("activo", False)
        st.info(f"**Estatus actual:** {'🟢 ACTIVO EN LA FLOTA' if activo_actual else '⚪ INACTIVO'}")

        with st.form("form_campana_global"):
            titulo_global = st.text_input(
                "Título de la Notificación",
                value=datos_global.get("titulo", "¡Feliz Navidad de parte de HayPunto! 🎄")
            )
            mensaje_global = st.text_area(
                "Mensaje Completo",
                value=datos_global.get("mensaje", "Queremos desearle unas felices fiestas. Agradecemos su lealtad y compromiso. ¡Seguimos creciendo juntos!")
            )
            tipo_global = st.selectbox(
                "Categoría",
                ["NAVIDAD", "FERIADO", "MANTENIMIENTO", "COMUNICADO GENERAL"]
            )

            col1, col2 = st.columns(2)
            with col1:
                btn_activar = st.form_submit_button("🚀 Activar para Toda la Flota", use_container_width=True)
            with col2:
                btn_desactivar = st.form_submit_button("🛑 Desactivar Anuncio", use_container_width=True)

        if btn_activar:
            if not titulo_global or not mensaje_global:
                st.error("Por favor completa el título y el mensaje.")
            else:
                ref_global.set({
                    "activo": True,
                    "titulo": titulo_global,
                    "mensaje": mensaje_global,
                    "tipo": tipo_global,
                    "fecha_actualizacion": datetime.now()
                })
                st.success("✅ ¡Campaña global activada con éxito! Todos los POS solventes la recibirán.")
                st.rerun()

        if btn_desactivar:
            ref_global.set({"activo": False}, merge=True)
            st.warning("⚠️ Campaña global desactivada. La flota vuelve a mostrar el mensaje de solvencia estándar.")
            st.rerun()

    # -------------------------------------------------------------
    # 2. CARGA MASIVA POR EXCEL (BIENVENIDAS A SERIALES NUEVOS)
    # -------------------------------------------------------------
    with tab_excel:
        st.markdown("#### Cargar Archivo de Campañas Específicas (`.xlsx`)")
        st.caption("Estructura requerida del Excel: Columnas `Serial`, `Titulo`, `Mensaje`, `Tipo`.")

        archivo_subido = st.file_uploader("Arrastra tu archivo Excel aquí", type=["xlsx", "xls"])

        if archivo_subido is not None:
            df_campanas = pd.read_excel(archivo_subido)
            st.dataframe(df_campanas.head(5), use_container_width=True)

            if st.button("📤 Enviar Campañas a Firebase", use_container_width=True):
                batch = db.batch()
                contador = 0
                total = 0

                with st.spinner("Procesando y sincronizando con Firestore..."):
                    for _, fila in df_campanas.iterrows():
                        serial = str(fila.get("Serial", "")).strip().upper()
                        tit = str(fila.get("Titulo", "Bienvenido a HayPunto 🎉")).strip()
                        msg = str(fila.get("Mensaje", "")).strip()
                        tip = str(fila.get("Tipo", "BIENVENIDA")).strip().upper()

                        if serial and msg:
                            doc_ref = db.collection("deudas").document(serial)
                            batch.set(doc_ref, {
                                "campana_activa": True,
                                "campana_titulo": tit,
                                "campana_mensaje": msg,
                                "campana_tipo": tip,
                                "fecha_campana": datetime.now()
                            }, merge=True)

                            contador += 1
                            total += 1

                            if contador == 400:
                                batch.commit()
                                batch = db.batch()
                                contador = 0

                    if contador > 0:
                        batch.commit()

                st.success(f"🎉 ¡Éxito! Se programaron campañas personalizadas para {total} terminales.")

    # -------------------------------------------------------------
    # 3. MENSAJE RÁPIDO A UN SOLO SERIAL
    # -------------------------------------------------------------
    with tab_individual:
        st.markdown("#### Enviar Mensaje Directo a un Solo Terminal")
        with st.form("form_serial_unico"):
            serial_target = st.text_input("Serial del POS (ej: NDB300004370)").strip().upper()
            titulo_ind = st.text_input("Título", value="¡Bienvenido a HayPunto! 🎉")
            mensaje_ind = st.text_area("Mensaje Personalizado", value="Estimado comercio, revise su correo registrado para conocer a detalle su plan postventa.")
            btn_enviar_uno = st.form_submit_button("📲 Enviar al POS", use_container_width=True)

        if btn_enviar_uno:
            if not serial_target or not mensaje_ind:
                st.error("Debes ingresar el serial y el mensaje.")
            else:
                doc_pos = db.collection("deudas").document(serial_target)
                doc_pos.set({
                    "campana_activa": True,
                    "campana_titulo": titulo_ind,
                    "campana_mensaje": mensaje_ind,
                    "campana_tipo": "BIENVENIDA",
                    "fecha_campana": datetime.now()
                }, merge=True)
                st.success(f"✅ Mensaje programado exitosamente para el serial **{serial_target}**.")
