# Despliegue de LATAM Flight Intelligence desde la consola AWS

Este procedimiento no requiere AWS CLI ni Terraform. Antes de comenzar se deben
rotar la Access Key y la contraseña que aparecieron en el documento local.

## 1. Publicar el código en GitHub

Integrar la rama `analisis/aplicacion-en-vivo` en `prod`. AWS Amplify solo puede
construir archivos que ya se encuentren en GitHub.

## 2. Empaquetar y subir la API

En el equipo:

```sh
python3 scripts/package_app_api.py
```

Se genera `dist/latam-flight-intelligence-api.zip`. En la consola de S3:

1. Abrir el bucket del data lake.
2. Crear el prefijo `application/`.
3. Subir el ZIP con la clave
   `application/latam-flight-intelligence-api.zip`.

El ZIP no contiene credenciales.

## 3. Crear la API con CloudFormation

1. AWS Console → **CloudFormation** → **Create stack** → *With new resources*.
2. Elegir **Upload a template file** y cargar
   `infra/aplicacion/cloudformation.yaml`.
3. Completar:
   - `CodeBucket`: bucket donde se subió el ZIP.
   - `LakeBucket`: bucket del data lake.
   - `AllowedOrigin`: `*` solo durante el primer despliegue.
   - Base de datos `latam_bigdata` y workgroup `latam-bigdata`.
4. Confirmar la creación de recursos IAM y crear el stack.
5. En **Outputs**, copiar `ApiUrl`.
6. Abrir `<ApiUrl>/health`. Debe responder JSON con `status: "ok"`.

La función es pública porque la aplicación también lo es, pero solo acepta
consultas GET predeterminadas. No ejecuta SQL recibido del usuario, tiene
concurrencia máxima de 2 y usa el límite de lectura del workgroup de Athena.

## 4. Crear la aplicación en Amplify

1. AWS Console → **AWS Amplify** → **Create new app** → **GitHub**.
2. Autorizar el repositorio y elegir la rama `prod`.
3. Amplify detectará `amplify.yml`.
4. En **Environment variables**, crear:
   - nombre: `APP_API_BASE`
   - valor: `ApiUrl` sin `/` al final.
5. Ejecutar **Save and deploy**.
6. Abrir la URL `https://...amplifyapp.com` y comprobar los siete módulos.

## 5. Restringir CORS

Cuando Amplify muestre la URL definitiva:

1. CloudFormation → stack de la aplicación → **Update**.
2. Cambiar `AllowedOrigin` de `*` a la URL de Amplify, sin `/` final.
3. Actualizar el stack.
4. Comprobar:
   - `/health`;
   - METAR de SBGR/SBSP;
   - consulta histórica del modelo definitivo;
   - filtros, exportaciones y simulador.

## 6. Qué se demuestra

- La aplicación está públicamente accesible por HTTPS.
- El modelo definitivo publicado se consulta desde `fact_vuelo` en Athena.
- Las probabilidades, niveles y versiones proceden del pipeline real.
- Los indicadores tienen respaldo local si AWS no responde.
- El METAR se consulta en el momento.
- El candidato experimental nunca se presenta como modelo desplegado.
